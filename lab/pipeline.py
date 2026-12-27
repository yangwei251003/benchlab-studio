"""Materialise one approved direction, check wiring and keep recoverable evidence."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from .fsops import move_new
import shutil
import tempfile
from .assembly import Model, TYPES, ident, cost, Budget
from .board import design
from .config import BASE, HOME, PYTHON, available, ensure_home, install_hint
from .circuit import Circuit
from .hardware import build, current_build, run, stamp, digest
from .inspect_board import confirm
from .workspace import Workspace, read_json, save_json
from .spec import validate, state_rule, DEVICE
from . import fwgen, evidence


def projected(spec):
    """Return a complete set so no intermediate write can switch just the diagram."""
    c=Circuit(spec)
    data={key+".json":json.dumps(d,ensure_ascii=False,indent=2)+"\n" for key,d in
          [("circuit",c.spec),("board",c.board),("assembly",c.assembly),("prices",c.prices)]}
    data["bom.csv"]="\ufeff"+c.csv()
    if spec["type"]=="controller":
        data["firmware/main.c"]=fwgen.MAIN
        data["firmware/pins.h"]=fwgen.header(spec)
    data["装配与验收.md"]=instructions(c)
    return data


def instructions(c):
    d=c.spec
    out=["# 装配与验收","","先在工作台运行软件验证。下列步骤都需要对照实际器件和数据手册。","",
         "## 备料与装配","","1. 在用料预算里切换面包板和 PCB，按实际库存标记已备，价格区间为教学估算。",
         "2. 断电核对引脚、尺寸、极性和接口顺序。依据逐线装配的孔位搭建，板上未标的孔留空。",
         "3. 面包板 A–E 同列相通。PCB 使用元件面视图，J 为独立外接焊点，按位号接引线。PCB 上不另焊面包板专用跳线。",
         "4. 先查供电与地之间无短路，再逐段检查同名网络。实物封装、加工间距和完整 DRC 尚需确认。","",
         "## 模块与作用",""]
    for m in c.modules.values():
        out.extend([f"**{m['title']}**　{m['role']} {m['pins']} {m['check']}",""])
    if d["type"]=="controller":
        out.extend(["## 程序接口","","目标为 STM32F103C8/CB。板子保持 BOOT0 低，供电方式按板卡资料核对。不要把探针的电源输出与板载电源并联。",
                    "","线路与 firmware/pins.h 由 circuit.json 同步生成。以下状态每 10 ms 检查一次。","",
                    "| 引脚 | 网络 |","| --- | --- |"])
        out.extend(f"| {k} | {v} |" for k,v in c.pins.items())
        out.extend(["","| 状态 | 点亮 | 条件 | 下一状态 |","| --- | --- | --- | --- |"])
        for i,s in enumerate(d["states"]):
            active="、".join("D"+str(x+1) for x in s["on"]) or "全灭"
            out.append(f"| {i} {s['label']} | {active} | {state_rule(s)} | {s['goto']} |")
        out.extend(["","## 受控上板","","1. 先独立核验主控和 3.3 V，再断电装回信号线。长期保存原程序备份，勿对来源不明的板子执行写入。",
                    "2. 只接一块已识别的目标。进入烧录调试，按实物核对并锁定。先重跑软件验证，再执行写入和校验。",
                    "3. 查看心跳与状态编号。按上表逐项触发，核对实际灯色、顺序和持续时间。记录光线、输入电压或按键条件。仿真和读回均不能代替现场效果。",
                    "4. 异常先断电。按顺序核对电源地、脚号、LED 极性、输入状态及固件版本。"])
        if d["input"]["kind"] in ("light","pot"):
            out.extend(["","ADC 阈值是 0–4095 码值，根据实际 3.3 V 参考和传感器特性重新标定。临界点附近应保持原状态，跨越另一阈值才返回。" if len(d["states"])==2 and {s["when"] for s in d["states"]}=={"above","below"} else "ADC 阈值是 0–4095 码值，需要实测标定。"])
    elif d["type"]=="harness":
        from .harness import limits
        info=limits(d)
        out.extend(["## 转接板检查","","此工程只设计无源转接板。模块电压与电流为输入的设计假设，必须对照每块实物复核。",
                    f"标称 {info['mv']/1000:g} V，负载预留 {info['demand']} mA，声明可用 {info['capacity']} mA。按单芯线独立焊点安装，不是模块直插封装。",
                    "所有模块、电源和仪器先拔下。对裸板和接线逐对测量，同名网络应相通，不同网络应绝缘。",
                    "确认无开路、短接和错脚，再单独核对每个模块的电平、上下拉和电流。禁止并联供电输出。",
                    "通信还要核对协议、地址和上拉电阻。软件验证不覆盖上电与协议运行。"])
    elif d["type"]=="divider":
        from .fixture import sweep
        result=sweep(d)
        load=f"{d['load']} Ω" if d["load"] else "不装，保留开路"
        out.extend(["## 直流分压测量","",f"R1 上臂 {d['top']} Ω，R2 下臂 {d['bottom']} Ω，R3 负载{load}。",
              f"先断电核对。将限流直流电源设为 {d['mv']/1000:g} V。电压表 COM 接公共地，V 接 OUT，核实直流电压档、量程和插孔后通电。",
              f"标称空载输出 {result['no_load']:.5g} V，按当前负载计算 {result['vout']:.5g} V。等效源电阻 {result['source_ohms']:.5g} Ω。",
              "计算假设电压表内阻无限大。若有偏差，核实实际输入并把表内阻与下臂并联重算。改线前断电，禁止把测量点直接当作电源。"])
    else:
        tau=d["r"]*d["nf"]*1e-9
        out.extend(["## 低通验证","",f"R = {d['r']} Ω，C = {d['nf']} nF，τ = {1000*tau:g} ms。",
                    "本项目不需要固件和探针。用限流、共地的 0–3.3 V 单极性阶跃信号，脉冲宽度至少 5τ。测输出到 63.2% 的时间。确认探头倍率与参考地。若有偏差，测量实际元件值并计入信号源内阻和探头负载。"])
    out.extend(["","## 接线索引",""])
    for i,w in enumerate(c.assembly["leads"],1):
        out.append(f"{i}. {w['net']}　{w['src']} → {w['dst']}　{w['tip']}"+("（仅面包板）" if w["scope"]=="bb" else ""))
    return "\n".join(out)+"\n"


def write_files(folder,data):
    for name,body in data.items():
        dest=folder/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(body,encoding="utf-8",newline="\n")


def validate_consistency(folder):
    """Compare source-of-truth, derived files and physical endpoints independently."""
    info=read_json(folder/"project.json")
    spec=validate(read_json(folder/"circuit.json"))
    expected="controller" if spec["type"]=="controller" else "passive"
    if info.get("kind")!=expected or info.get("target")!=(DEVICE if expected=="controller" else {"divider":"DC","rc":"RC","harness":"Harness"}[spec["type"]]):
        raise ValueError("工程目标与电路定义不符。请恢复 project.json 或创建新分支。")
    c=Circuit(spec)
    model=Model(folder)
    if c.board!=model.pcb:raise ValueError("board.json 的焊盘、走线或阻值与电路定义冲突，请恢复或重新生成。")
    if c.assembly!=model.data:raise ValueError("assembly.json 的器件、引脚、网络或装配步骤与电路定义冲突。")
    if c.prices!=model.budget.prices:raise ValueError("prices.json 选型与电路不符。实际报价请用预算页录入。")
    if (folder/"bom.csv").read_text(encoding="utf-8-sig")!=c.csv():
        raise ValueError("bom.csv 与器件清单不一致，需重新生成。")
    if expected=="controller":
        for variant in TYPES:
            actual={k[5:]:v for k,v in model.relation[variant][1].items() if k.startswith("host:")}
            if actual!=c.pins:raise ValueError(f"{TYPES[variant]} 端点与主控引脚分配不一致")
        h=(folder/"firmware/pins.h").read_text(encoding="utf-8-sig")
        if h!=fwgen.header(spec):
            raise ValueError("firmware/pins.h 与电路引脚或状态配置不一致。请在电路定义中修改并生成新版本。")
        if '#include "pins.h"' not in (folder/"firmware/main.c").read_text(encoding="utf-8-sig"):
            raise ValueError("main.c 未引用已核对的 pins.h，请恢复引用并重新编译。")
    return model


def allocate(home):
    projects=home/"projects"
    nums=[int(f.name) for f in projects.iterdir() if f.is_dir() and f.name.isdecimal() and len(f.name)<=8]
    return projects/f"{max([2]+nums)+1:03d}"


def materialise(brief,choice,home=HOME):
    """No model tool calls this. Choice approval stays in the local UI."""
    from .targets import BOARDS, board
    home=ensure_home(Path(home))
    folder=allocate(home)
    title=brief["title"].strip()
    if not title or len(title)>90:raise ValueError("请提供 1–90 字的工程名称。")
    with tempfile.TemporaryDirectory(dir=home) as parent:
        temp=Path(parent)/"draft"
        temp.mkdir()
        goal=brief["goal"]
        spec=choice.get("spec")
        sample=choice.get("example")
        if spec:
            spec=validate(spec)
            controller=spec["type"]=="controller"
            info=dict(name=title,goal=goal,kind="controller" if controller else "passive",
                      version=3,target=DEVICE if controller else {"divider":"DC","rc":"RC","harness":"Harness"}[spec["type"]])
            save_json(temp/"project.json",info)
            write_files(temp,projected(spec))
            model=validate_consistency(temp)
            for row in model.budget.prices:
                if row["code"] in choice.get("owned",[]):model.budget.mark(row,True)
        elif sample in ("001","002"):
            src=BASE/"projects"/sample
            for name in ("views","firmware","design"):
                shutil.copytree(src/name,temp/name,ignore=shutil.ignore_patterns("*.blend*","*-check.json"))
            for name in ("assembly.json","board.json","prices.json","bom.csv","装配与验收.md","wiring.svg"):
                if (src/name).exists():shutil.copyfile(src/name,temp/name)
            save_json(temp/"project.json",dict(read_json(src/"project.json"),name=title,goal=goal))
            model=Model(temp)
            save_json(temp/"inventory.json",{ident(r):r["code"] in choice.get("owned",[]) for r in model.budget.prices})
        else:
            key=choice.get("target","study")
            if key!="study" and key not in BOARDS:raise ValueError("不支持的目标板。请重新比较方案。")
            is_mcu=key in BOARDS
            info=dict(name=title,goal=goal,version=3,kind="generic" if is_mcu else "study",
                      target=board(key).name if is_mcu else "自定义研究")
            if is_mcu and not board(key).legacy:info.update(board=key,version=4)
            save_json(temp/"project.json",info)
            if is_mcu:
                (temp/"firmware").mkdir()
                if board(key).legacy:shutil.copyfile(BASE/"firmware/default.c",temp/"firmware/main.c")
            (temp/"需求与验证.md").write_text("# "+title+"\n\n"+goal+"\n\n"+choice.get("detail","")+
                "\n\n## 交付检查\n\n标明选型，列出可复现步骤、假设和未测部分。请在工程对话中继续。",encoding="utf8")
        record={"brief":brief,"chosen":{k:v for k,v in choice.items() if k!="spec"},"at":stamp()}
        save_json(temp/"decision.json",record)
        move_new(temp,folder)
    return folder


def _trace(folder,data):
    with (folder/"build/trace.csv").open("w",encoding="utf-8-sig",newline="") as out:
        w=csv.writer(out)
        w.writerow(data["columns"])
        w.writerows(data["faults"] if data["kind"]=="harness" else data["frames"])


def run_pipeline(folder,progress=lambda _:None):
    """Rerun from stable inputs. Never overwrite edits or communicate with hardware."""
    folder=Path(folder).resolve()
    ws=Workspace(folder)
    kind=ws.info.get("kind","generic")
    record=folder/"build/workflow.json"
    record.parent.mkdir(parents=True,exist_ok=True)
    steps=[]
    state={"steps":steps,"at":stamp(),"mode":"software","status":"working"}
    def update(name):
        state["current"]=name
        save_json(record,state)
        progress(name)
    def passed(name):
        steps.append(name)
        save_json(record,state)
    (folder/"build/receipt.json").unlink(missing_ok=True)
    try:
        update("核对器件、网络与目标")
        if kind in ("controller","generic","tag","agv"):
            from .targets import project_board
            target=project_board(folder)
            if not target.legacy and not (folder/"io.json").is_file():
                raise ValueError("尚未为 "+target.name+" 分配接口。请在工程内选择团队开发或让 Codex 执行 io_plan。")
        revision=evidence.revision(folder)
        model=None
        io=kind=="generic" and (folder/"io.json").is_file()
        if io:
            from .io_plan import confirm_io
            from .io_fixture import validate
            board=confirm_io(folder)
            validate(board.spec,read_json(folder/"scenarios.json"))
        if kind in ("controller","passive"):
            model=validate_consistency(folder)
        elif (folder/"assembly.json").is_file():
            model=Model(folder)
        elif kind in ("agv","tag"):raise ValueError("示例接线定义缺失，请重新复制示例。")
        if model:
            passed("两版接线")
            update("生成并读回 PCB、原理图与网络")
            state["design"]=design(folder)
            state["board"]=confirm(folder,model)
            state["board_hash"]=evidence.board_stamp(folder)
            passed("设计读回")
        elif (folder/"board.json").exists():
            state["design"]=design(folder)
            passed("铜线初检")
        if kind in ("controller","passive"):
            spec=read_json(folder/"circuit.json")
            if kind=="controller":
                update("交叉编译 STM32 固件")
                state["build"]=build(folder)
                passed("ARM 编译")
                update("复位运行、输入边界与 GPIO 逐帧校验")
                if not available("unicorn"):raise RuntimeError(install_hint("ARM 仿真","Unicorn"))
                data=json.loads(run([PYTHON,"-X","utf8","-m","lab.fixture",folder],BASE,timeout=60,stdout_only=True))
                result=read_json(folder/"build/result.json")
                if data["sha256"]!=result["sha256"] or not current_build(folder,result):
                    raise ValueError("仿真期间二进制或源码已改变。请重跑验证。")
                data["source_sha256"]=result["source_sha256"]
                summary=f"ARM 仿真通过 · {len(data['frames'])} 帧 · {len(data['cases'])} 组检查"
            elif spec["type"]=="harness":
                from .harness import verify
                update("比对两版通断矩阵并注入断线与网间短接")
                data=verify(spec,model)
                summary=f"转接板通断仿真通过 · {data['pairs']} 对端点 · {len(data['faults'])} 个单故障"
            elif spec["type"]=="divider":
                from .fixture import sweep
                update("扫描输入电压并核对节点方程、等效源与电流")
                data=sweep(spec)
                summary=f"直流扫描通过 · {len(data['frames'])} 点 · 输出 {data['vout']:.5g} V"
            else:
                from .fixture import analog
                update("数值积分并与解析式对照")
                data=analog(spec)
                summary=f"RC 瞬态通过 · {len(data['frames'])} 点 · {data['fc']:.5g} Hz"
            data.update(at=stamp(),board=state["board"],wiring=model.report())
            _trace(folder,data)
            save_json(folder/"build/simulation.json",data)
        elif io:
            from .io_fixture import trace
            update("按 I/O 方案交叉编译应用与驱动")
            state["build"]=build(folder)
            passed("ARM 编译" if target.legacy else target.tool+" 编译")
            update(target.boundary)
            from .target_tools import require
            require(target)
            data=json.loads(run([PYTHON,"-X","utf8","-m","lab.io_fixture",folder],BASE,timeout=150,stdout_only=True))
            result=read_json(folder/"build/result.json")
            if data["sha256"]!=result["sha256"] or not current_build(folder,result):
                raise ValueError("仿真期间二进制或源码已改变。请重跑验证。")
            data.update(at=stamp(),board=state["board"],wiring=model.report(),source_sha256=result["source_sha256"])
            trace(folder,data)
            save_json(folder/"build/simulation.json",data)
            summary=f"{target.sim}通过 · {len(data['runs'])} 个场景 · {data['ticks']} 帧 · {data['checks']} 项断言"
        elif kind in ("tag","agv"):
            update("编译并运行专用 ARM 软件检查")
            if not available("unicorn"):raise RuntimeError(install_hint("ARM 仿真","Unicorn"))
            if kind=="agv":summary=ws.agv_check()
            else:
                from .sim import simulation
                summary=simulation(folder)
            passed("ARM 编译")
            if kind=="tag":
                meta=read_json(folder/"build/result.json")
                save_json(folder/"build/simulation.json",dict(at=stamp(),kind="tag",cases=["有效标签","CRC 错误","未接标签","总线低"],
                          sha256=meta["sha256"],source_sha256=meta["source_sha256"],board=state["board"],wiring=model.report()))
        else:
            if kind=="generic":
                update("编译自定义固件")
                state["build"]=build(folder)
                passed("ARM 编译")
            summary="没有匹配的自动仿真模型，需为此工程补充验证方案。"
            state.update(status="partial",summary=summary)
            save_json(record,state)
            ws.log(summary)
            return state
        if evidence.revision(folder)!=revision:raise ValueError("验证期间输入文件已变化，需重新检查。")
        passed("软件仿真")
        evidence.receipt(folder,summary)
        state.update(summary=summary,status="verified",current="待现场核对")
        save_json(record,state)
        ws.log(summary)
        return state
    except Exception as err:
        state.update(status="failed",error=str(err)[-2500:])
        save_json(record,state)
        ws.log("验证中断  "+state["current"]+"  "+str(err)[:400])
        raise
