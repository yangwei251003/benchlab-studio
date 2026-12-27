"""Private staging, black-box gates and promotion of reviewed project deliverables."""
from __future__ import annotations

from pathlib import Path
import json
import shutil
import tempfile

from . import evidence
from .acceptance import probes
from .assembly import Model
from .board import design
from .blackbox import pack
from .config import BASE
from .fsops import move_new
from .hardware import build, checked_sources, stamp, digest
from .inspect_board import confirm
from .intake import budget_limit
from .io_plan import apply, confirm_io, bridge_counts, Backplane
from .io_fixture import validate
from .pipeline import allocate, run_pipeline
from .workspace import read_json, save_json, Workspace
from .team_store import sources, strict, ROLES, WORKERS, SECTIONS, TEAM, efficiency
from .team_contract import code_of, tests_of, docs_of
from .targets import project_board, profile, limits


def check_files(folder):
    if read_json(folder/"project.json",{}).get("kind")!="generic" or (folder/"circuit.json").exists():
        raise ValueError("协作开发用于开放式主控工程。其它项目仍可运行原软件验证。")
    b=project_board(folder)
    firmware=strict(folder/"firmware")
    checked_sources(folder)
    allowed={"main.c","io.h","logic.c"}
    if any(f.name not in allowed for f in firmware.iterdir() if f.suffix in (".c",".h")):
        raise ValueError("检测到其它应用模块，已保护自定义源码。请用工程对话继续。")
    if (folder/"io.json").exists():confirm_io(folder,complete=False)
    elif not b.legacy:
        if any(firmware.iterdir()):raise ValueError("已有自定义应用，原文件已保护。请另建工程或在工程内继续编辑。")
    elif ((firmware/"main.c").read_text(encoding="utf-8-sig")!=(BASE/"firmware/default.c").read_text(encoding="utf-8-sig")
          or any((folder/n).exists() for n in ("firmware/logic.c","scenarios.json","firmware/io.h"))):
        raise ValueError("自定义入口已保留。请用原工程对话继续，或另建开放式 F103 工程。")


def audit_copy(source):
    """Create a new numbered project; do not copy builds, equipment IDs, chat, team or field data."""
    source=strict(source)
    check_files(source)
    confirm_io(source,complete=False)
    before=sources(source)
    home=source.parents[1]
    dest=allocate(home)
    with tempfile.TemporaryDirectory(dir=home) as temp:
        stage=Path(temp)/"review"
        stage.mkdir()
        for name in before:
            out=stage/name
            out.parent.mkdir(exist_ok=True)
            shutil.copyfile(strict(source/name),out)
        if sources(stage)!=before or sources(source)!=before:raise ValueError("复制期间原工程发生了变化，请重试。")
        info=read_json(stage/"project.json")
        info["name"]=(info["name"][:74]+" · 独立复审")
        save_json(stage/"project.json",info)
        save_json(stage/"audit-source.json",dict(number=source.name,sha=digest(pack(before).encode())))
        move_new(stage,dest)
    return dest


def contract_text(p):
    return "\n".join(f"{i}. {rule}" for i,rule in enumerate(p["contract"],1))


def wiring_notes(plan):
    """Build the safety-critical section from the same terminal data as both diagrams."""
    hw=Backplane(plan["spec"])
    m=hw.modules
    leads=hw.assembly["leads"]
    target=hw.target
    ends={(a["src"],a["dst"],a["net"]) for a in leads}
    if (("power:USB","host:USB","USB") not in ends or
        not any(a=="host:"+target.rail_pin and b.startswith("@") and c==target.rail for a,b,c in ends)):
        raise ValueError("供电端子与主控稳压路径不一致，请重新审核设计。")
    parts=[plan["budget"].replace("详见 wiring 的 owned","详见材料清单").replace("、外部 5V 预留 0 mA","，无板外动力支路"),
           "先依《装配与验收》断电检查通断与绝缘，按工作区的逐线表接线。以下各项与图纸共用同一份端子定义。",
           "- **逻辑电源**　限流 5 V → 主控 USB → "+("板载稳压 → " if target.rail=="3V3" else "")+target.rail+" 逻辑列。"+m["power"]["pins"]+
           m["power"]["check"]+target.rail_pin+" 是板端输出，禁止从外部反向供电。"+("5 V 不得接入 GPIO 或 3V3 列。" if target.rail=="3V3" else "不得接入仅支持 3.3 V 的模块。"),
           "- **调试**　"+(m["link"]["pins"]+m["link"]["check"] if target.legacy else target.boot+" 软件验证不触碰设备。")]
    if "aux" in m:
        parts.append("- **板外负载**　"+m["aux"]["pins"]+m["aux"]["role"]+m["aux"]["check"]+
                     "负载地与逻辑地在星点单点连接。")
    for key,mod in m.items():
        if key in ("power","link","host","panel","aux"):continue
        name=mod["title"] if key.startswith(("pr","ledr")) or key=="CLKPD" else mod["label"]
        parts.append("- **"+name+"**　"+mod["pins"]+(mod["role"] if key=="CLKPD" else ""))
    if "POT" in m:
        contacts={x for a,b,_ in ends for x in (a,b) if x.startswith("POT:")}
        if contacts!={"POT:CCW","POT:W","POT:CW"}:raise ValueError("旋钮三端布线不完整。")
        parts.append("- **旋钮方向**　"+m["POT"]["role"]+m["POT"]["check"])
    if "CELL" in m:
        terminals=[a+ " ↔ "+b for a,b,_ in sorted(ends) if a.startswith("HX711:") and b.startswith("CELL:")]
        if len(terminals)!=4:raise ValueError("全桥四线端子数量不符。")
        parts.append("- **全桥端子**　"+"、".join(terminals)+"。"+m["CELL"]["check"])
    return "\n\n".join(parts[:2])+"\n\n"+"\n".join(parts[2:])


def guide(data):
    entries=[("setup","断电装配与选购"),("operate","第一次使用"),("checklist","验收与排错"),("limits","现场边界")]
    if "wiring" in data:entries.insert(0,("wiring","供电、端子与预算 · 由接线图生成"))
    return "# 操作与验证\n\n"+"\n\n".join("## "+title+"\n\n"+data[k] for k,title in entries)+"\n"


def blueprint(p):
    goal=""
    if p.get("scope"):
        goal="## 独立验收条件\n\n"+"\n".join("- **"+a+"**　"+b for a,b in p["scope"]["criteria"])
        goal+="\n\n"+p["scope"]["reason"]+"\n\n"
    spec=p["spec"]
    b=profile(spec)
    platform=(f"## 选型与工具\n\n**{b.name}**　{b.cpu} · {b.clock} · {b.volts} 逻辑 · {b.tool}\n\n"
              +p.get("selection","")+"\n\n")
    for field,name in (("inputs","输入"),("leds","指示灯")):
        if spec[field]:
            platform+=f"- {name}　"+"、".join(x["label"]+" → "+x["pin"] for x in spec[field])+"\n"
    if spec.get("oled"):platform+=f"- 显示　{b.oled}，SDA → {b.sda}，SCL → {b.scl}\n"
    if spec.get("servo"):platform+=f"- 独立供电的位置舵机　信号 → {b.pwm}\n"
    if spec.get("pot"):platform+=f"- 线性旋钮　滑臂经 1 kΩ → {b.knob}，原码 0–{b.adc_max}，10 ms 采样\n"
    if spec.get("hx711"):platform+="- HX711　DOUT → PB10，PD_SCK → PB11\n"
    platform+=f"- 程序交付　`build/{b.deliverable}`。{b.boot}\n\n"+b.boundary+"\n\n"
    return ("# 方案设计\n\n"+platform+goal+"## 接口与判定约定\n\n"+contract_text(p)+"\n\n## 分工\n\n"+
            "\n".join(f"- **{ROLES[k]}**　{p['tasks'][k]}" for k in WORKERS)+
            "\n\n## 载板和预算\n\n"+p["budget"]+"\n\n原理、引脚和供电见《装配与验收》。单价为估算，库存兼容性和采购报价需复核。\n")


def report(j,summary,rig,extra):
    timing=efficiency(j.data["events"])
    out=["# 协作验收记录","","## 软件验证","",summary,"","只在软件台架运行。没有连接探针、烧录、测量或证明真实硬件效果。","",
         "固件 SHA-256 `"+rig["sha256"]+"`。下表为复位回放。逐帧断言计入次数，底层守卫和确定性重放另计。","",
         "|组别|场景|帧数|行为断言|结果|","|---|---|---:|---:|---|"]
    for key,name in (("original","原始验收"),("guard","独立对照"),("qa","独立功能"),("stress","压力反例"),("auto","自动守卫")):
        for row in rig["groups"].get(key,[]):
            out.append(f"|{name}|{row['name']}|{row['ticks']}|{row['checks']}|通过|")
    out+=["",rig.get("boundary","")+"自动守卫验证逻辑周期、输入极性、输出范围、已声明状态和同输入初始化一致性。"
          "随机组合按接口固定种子生成，不能替代业务断言。","",
          f"共 {rig['ticks']} 帧，{rig['assertions']} 项断言，{rig['samples']} 次转换。"
          f"复位轨迹 {rig['repeat']}，激励标识 {rig['stimulus']}。",
          "本轮观察到的状态 "+", ".join(map(str,rig["states"]))+"。未观察到的声明状态 "+
          (", ".join(map(str,sorted(set(rig["declared"])-set(rig["states"])))) or "无")+"。","",
          "## 规则与用例对照","","序号对应《方案设计》。覆盖关系由测试作者标注，须对照回放理解。",""]
    recoveries=sum(row.get("recoveries",0) for row in rig["groups"].get("auto",[]))
    if recoveries:
        out[7:7]=[f"断屏注入后，已核对 {recoveries} 次重新初始化、整屏写入与点亮命令。",""]
    for key in ("qa","stress"):
        payload=j.get(key)
        for c,ids in zip(payload["cases"],payload["covers"]):
            out.append("- "+c["name"]+"　→　"+", ".join(map(str,ids)))
    out+=["","## 审核记录","",f"模型任务峰值并发 {timing['peak']}，重叠时间 {timing['overlap']/1000:.1f} 秒。"
          "这是并发观测，未做同题串行耗时承诺。",""]
    for e in j.data["events"]:
        if e["kind"] in ("approve","return","correction"):
            out.append("- "+e["note"].replace("\n"," ")[:280])
    if extra:
        out+=["","## 独立回放附录","","原验收场景保留。本批补充场景单独在台架运行，未挤占原场景容量。","",
              "```json",pack(extra),"```"]
    return "\n".join(out)+"\n"


class Project:
    def __init__(self,j):
        self.j=j
        self.folder=j.folder
        self.work=strict(j.root/("trial-"+stamp()))
        self.work.mkdir()
        self.plan=None
        self.compiled=None
        self.original=None
        check_files(self.folder)
        info=read_json(self.folder/"project.json")
        decision=read_json(self.folder/"decision.json",{})
        self.brief=dict(title=info["name"],goal=info["goal"],platform=limits(project_board(self.folder)),brief=decision.get("brief",{}),
                        chosen=decision.get("chosen",{}))
        if "audit" not in j.data:
            j.data["audit"]=(self.folder/"io.json").is_file()
            if j.data["audit"] and not (self.folder/"audit-source.json").is_file():
                raise ValueError("已有设计只在独立复审副本上修改。请点独立复审。")
        self.existing=confirm_io(self.folder,complete=False).spec if j.data["audit"] else None
        if self.existing:
            self.original=read_json(self.folder/"scenarios.json",[])
            if self.original:validate(self.existing,self.original)
            f=self.folder/"firmware/logic.c"
            self.original_code=f.read_text(encoding="utf8") if f.exists() else ""
        for name in ("project.json","decision.json","inventory.json"):
            if (self.folder/name).is_file():shutil.copyfile(strict(self.folder/name),self.work/name)
        (self.work/"firmware").mkdir()

    def plan_context(self):
        context=dict(selected=self.brief)
        if self.existing:
            context["existing"]=self.existing
            context["historical_tests"]=[c["name"] for c in self.original]
            for name in ("方案设计.md","使用说明.md"):
                if (self.folder/name).is_file():context[name]=(self.folder/name).read_text(encoding="utf-8-sig")[:5000]
        return context

    def prepare(self,p):
        """Prove the design in isolation before the lead may make the first release."""
        info=apply(self.work,p["spec"])
        model=Model(self.work)
        design(self.work)
        confirmed=confirm(self.work,model)
        wiring=model.report()
        try:limit=budget_limit(self.brief["brief"].get("budget","未定"))
        except ValueError:limit=None
        if limit is not None and min(v["needed"][0] for v in wiring["versions"].values())>limit:
            raise ValueError("两版最低补购均超出预算。请复核配套材料，不能通过漏项降低价格。"+info.split(" 已写入")[0])
        self.plan=dict(p,budget=info.split(" 已写入")[0],network=wiring,pcb=confirmed,
                       selection=self.brief["chosen"].get("reason",""))
        scale=p["spec"].get("hx711",{}).get("scale")
        message=self.plan["budget"]+"。已读回接口、网表和载板。"+pack(dict(pins=p["spec"]["inputs"],network=wiring))
        if scale:
            message+=f" 理论参考跨度 {bridge_counts(scale)} 码。请核对规则、示例与 {scale['min']}–{scale['max']} 码窗口一致，灵敏度与选型一致。"
        return message

    def release(self,why):
        if not self.plan:raise ValueError("需要先通过 plan 校验。")
        j=self.j
        j.fence()
        if not self.existing:
            apply(self.folder,self.plan["spec"])
            j.data["inputs"]=sources(self.folder)
        design(self.folder)
        model=Model(self.folder)
        confirm(self.folder,model)
        confirm_io(self.folder,complete=False)
        if model.report()["wiring_id"]!=self.plan["network"]["wiring_id"]:raise ValueError("实际工程与批准网络不一致。")
        j.stage("lead","plan",self.plan,self.plan["budget"])
        j.approve("plan",why,file_changes=True)

    def submission(self,k,text):
        j=self.j
        old=j.data["cards"].get(k)
        d=self.plan["spec"]
        if k=="code":
            src=self.original_code if self.existing and text.strip()=="KEEP" and self.original_code else code_of(text,d)
            self.compile(src)
            return dict(source=src,build=self.compiled),self.compiled["note"]
        if k=="docs":
            if not hasattr(self,"editor_draft"):self.editor_draft={}
            data=docs_of(text,self.editor_draft)
            data["wiring"]=wiring_notes(self.plan)
            return data,f"装配、操作、验收与排错 · {len(guide(data))} 字"
        payload=tests_of(text,self.plan,k,j.get(k,pending=True) if old else None)
        rows=payload["cases"]
        other="stress" if k=="qa" else "qa"
        names=[x["name"] for x in (self.original or [])+probes(self.plan)]
        if other in j.data["cards"]:names+=[x["name"] for x in j.get(other,pending=True)["cases"]]
        if any(c["name"] in names for c in rows):raise ValueError("与已交付的测试重名，请用更具体的短名。")
        return payload,f"{len(rows)} 个独立场景 · {sum(s[0] for c in rows for s in c['steps'])/1000:g} 秒输入"

    def compile(self,source):
        (self.work/"firmware/logic.c").write_text(source,encoding="utf8",newline="\n")
        note=build(self.work)
        meta=read_json(self.work/"build/result.json")
        self.compiled=dict(note=note,sha256=meta["sha256"],bytes=meta["bytes"])

    def suites(self):
        suites={}
        guard=probes(self.plan)
        if guard:
            seen={r["name"] for r in self.original or []}
            for row in guard:
                while row["name"] in seen:row["name"]="复核·"+row["name"]
            suites["guard"]=guard
        suites.update({k:self.j.get(k,pending=True)["cases"] for k in ("qa","stress")})
        if self.original:suites["original"]=self.original
        return suites

    def ship(self,summary,rig,progress):
        j=self.j
        j.fence()
        if not rig["ok"] or not rig.get("repeat"):raise ValueError("台架尚未通过。")
        if not all(j.data["cards"][k]["approved"] for k in ("plan",*WORKERS,"rig")):
            raise ValueError("未完成全部审核。")
        base=self.original or []
        extras=self.suites()
        rows=extras["qa"]+extras["stress"]+extras.get("guard",[])
        combined=base+rows
        appendix=[]
        try:validate(self.plan["spec"],combined)
        except ValueError:
            if base:combined,appendix=base,rows
            else:
                combined=extras["qa"]+extras["stress"]
                validate(self.plan["spec"],combined)
                appendix=extras.get("guard",[])
        notes=report(j,summary,rig,appendix)
        if j.get("docs").get("wiring")!=wiring_notes(self.plan):
            raise ValueError("操作指南的供电与接线数据已变更。请按现有工程复审副本。")
        ws=Workspace(self.folder)
        files={"firmware/logic.c":j.get("code")["source"],"scenarios.json":pack(combined),
               "使用说明.md":guide(j.get("docs")),"方案设计.md":blueprint(self.plan),"测试报告.md":notes}
        for name,text in files.items():
            target=strict(self.folder/name)
            if target.is_file() and target.read_text(encoding="utf-8-sig")==text:continue
            j.fence()
            ws.write_file(name,text,"团队审签")
            j.data["inputs"][name]=digest(target.read_bytes())
            j.event("rig","working","已同步 "+name,kind="publish")
        state=run_pipeline(self.folder,progress)
        j.fence()
        ok,why=evidence.check(self.folder)
        if not ok or rig["sha256"]!=read_json(self.folder/"build/result.json")["sha256"]:
            raise ValueError("交付固件未通过版本与台架一致性复核。"+why)
        return dict(summary=summary,report=notes,receipt=why,sha256=rig["sha256"],extra=bool(appendix),
                    revision=evidence.revision(self.folder))
