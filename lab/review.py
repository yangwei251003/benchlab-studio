"""A stage derives from its evidence. Status edits cannot certify a physical result."""
from __future__ import annotations

from datetime import datetime
import json
import re
from pathlib import Path
from .fsops import move_new
import tempfile
import zipfile
from .config import BASE
from .hardware import current_build, digest, stamp
from .workspace import read_json, save_json
from .evidence import check, revision, hardware_status, board_stamp
from .assembly import Model, cost, TYPES


def overview(folder):
    info=read_json(folder/"project.json")
    kind=info.get("kind","generic")
    digital=kind in ("agv","tag","controller","generic")
    work=read_json(folder/"build/workflow.json",{})
    decision=read_json(folder/"decision.json",{})
    valid,summary=check(folder)
    model=None
    reason=""
    try:
        if kind in ("passive","controller"):
            from .pipeline import validate_consistency
            model=validate_consistency(folder)
        elif (folder/"assembly.json").is_file():
            if (folder/"io.json").exists():
                from .io_plan import confirm_io
                confirm_io(folder,complete=False)
            model=Model(folder)
    except (TypeError,ValueError,KeyError,OSError,AttributeError,IndexError) as exc:
        reason=str(exc)
        valid=False
    starter=(kind=="generic" and (folder/"firmware/main.c").is_file() and
             (folder/"firmware/main.c").read_bytes()==(BASE/"firmware/default.c").read_bytes())
    built=digital and not starter and current_build(folder)
    simulated=valid and (not digital or built)
    manual=read_json(folder/"data/observations.json",[])
    next_step=("")
    if reason:next_step="修正电路定义或新建修订版"
    elif work.get("status")=="failed":next_step="修复后重跑软件验证"
    elif not model:next_step="在工程对话中补齐选型与电路"
    elif not simulated:next_step="运行软件验证"
    else:next_step="核对实物与供电，完成现场检查"
    if kind in ("study","generic") and work.get("status")=="partial":
        next_step="补充与工程匹配的测试方法"
    if starter:next_step="打开工程对话，按方案生成接线、应用和测试"
    elif (folder/"io.json").exists() and not (folder/"firmware/logic.c").exists():next_step="继续工程对话，完成应用逻辑与验证场景"
    from .field import conclusion
    field_ok,field_note=conclusion(folder)
    field_ok=bool(field_ok and valid and model)
    if field_ok:next_step="已留存操作者确认，可整理交接资料"
    pcb=bool(model and (folder/"design/board.epcb2").is_file() and (valid or work.get("board_hash")==board_stamp(folder)))
    price="  /  ".join(TYPES[v]+" "+cost(model.budget.total(v)) for v in TYPES) if model and model.budget.prices else "待核价"
    selected=decision.get("chosen",{}).get("name","示例工程" if kind in ("agv","tag") else "自定义项目")
    phases=[
        ("需求与方案",bool(info.get("goal")),"目标、器材、预算、难度",selected,"确认方向后再创建工程"),
        ("选型与材料",bool(model and model.budget.prices) and (folder/"bom.csv").is_file(),"选定的方向和可复用器件",price,"清单含规格、数量和估价依据"),
        ("电路与接线",pcb,"器件额定值、引脚与装配方式",f"{len(model.modules)} 个模块 · {len(model.by_net)} 组网络" if model else "缺少可校验的连接表","两版端点一致且 PCB 与源数据读回一致"),
        (("固件与编译" if digital else "电路模型"),built if digital else (kind=="passive" and valid),
         "引脚配置与 C 源码" if digital else "电源、分压电阻与负载" if info.get("target")=="DC" else "模块引脚、方向与声明电流" if info.get("target")=="Harness" else "电阻与电容参数",
         (str(read_json(folder/"build/result.json",{}).get("bytes",0))+" B · 当前二进制") if built else ("初始心跳 · 待实现" if starter else "待编译" if digital else "直流节点方程" if info.get("target")=="DC" else "理想通断矩阵" if info.get("target")=="Harness" else "一阶低通方程" if kind=="passive" else "待定义"),
         "当前固件与源文件匹配" if digital else "模型与选型参数匹配"),
        ("软件验证",simulated,"当前工程与匹配夹具",summary if not reason else reason,"仿真结果绑定到当前输入与产物"),
        ("现场验收",field_ok,"装配、实测表与现场确认",(field_note or hardware_status(folder))+(" · 观察 "+str(len(manual))+" 条" if manual else ""),"实际核对装配、实测范围和效果。控制板还需要写入校验与心跳")]
    if info.get("board") and info["board"]!="f103":
        phases[-1]=(*phases[-1][:-1],"核对板型、固件版本与外部写入校验，实测后由操作者确认，不含自动心跳读回")
    return dict(info=info,kind=kind,valid=valid,work=work,decision=decision,phases=phases,model=model,price=price,
                summary=summary,error=reason or (work.get("error","") if work.get("status")=="failed" and not valid else ""),
                next=next_step,verified=sum(1 for s in phases if s[1]))


def observe(folder,text):
    text=text.strip()
    if not 1<=len(text)<=3000:raise ValueError("请输入 1–3000 字的现场条件、结果或待处理现象。")
    dest=folder/"data/observations.json"
    items=read_json(dest,[])
    items.append(dict(at=stamp(),revision=revision(folder),text=text,source="manual"))
    save_json(dest,items)


USUAL_NOTES=("使用说明.md","项目说明.md","测试计划.md","方案设计.md","测试报告.md")


def optional_notes(folder):
    """Only directly owned text notes are eligible. Opt in per local handover."""
    base=Path(folder).resolve()
    return sorted(p.name for p in base.glob("*.md")
        if p.is_file() and p.resolve()==p and p.name not in (*USUAL_NOTES,"交接说明.md","装配与验收.md","需求与验证.md")
        and re.fullmatch(r"[\w-]{1,60}\.md",p.name)
        and not re.match(r"(?i)^(?:chat|auth|credentials|登录|聊天|密码|私密|备份)",p.name)
        and p.stat().st_size<=512*1024)


def export(folder,notes=()):
    """Exclude conversations, photos, logs, private records, binaries and original flash."""
    folder=folder.resolve()
    status=overview(folder)
    allowed=["project.json","circuit.json","io.json","scenarios.json","board.json","assembly.json","prices.json","bom.csv","装配与验收.md","checks.json",
             "需求与验证.md","wiring.svg"]
    allowed.extend(USUAL_NOTES)
    if notes:
        names=set(notes)
        if not names.issubset(optional_notes(folder)):raise ValueError("附加文档已变更或不符合归档条件，请重新勾选。")
        allowed.extend(sorted(names))
    if status["valid"]:
        allowed.extend("design/"+name for name in ("netlist.json","board.epcb2","schematic.svg","pcb.svg","pads.csv"))
        allowed.extend("build/"+name for name in ("receipt.json","simulation.json","trace.csv","drive.json"))
    for sub,suffixes in (("firmware",{".c",".h"}),("views",{".png",".npz",".json"})):
        allowed.extend(sub+"/"+p.name for p in (folder/sub).glob("*") if p.suffix.lower() in suffixes)
    dest=folder/"exports"
    dest.mkdir(exist_ok=True)
    zip_path=dest/("BenchLab-"+folder.name+"-"+stamp()+".zip")
    with tempfile.TemporaryDirectory(dir=dest) as t:
        tmp=Path(t)
        summary=["# "+status["info"]["name"],"",status["info"]["goal"],"",
                 "## 验证与边界","","现场状态仅为导出时的操作者记录，不携带实测凭据，接收方需独立核实。","","此包为离线交接快照，按 BenchLab Studio 3 的同版本程序重新运行软件验证。原程序备份、实机标识、聊天、照片和安装环境不在包内。",
                 "","| 阶段 | 判定 | 成果 | 通过条件 |","| --- | --- | --- | --- |"]
        for name,ok,inputs,result,criteria in status["phases"]:
            summary.append("| "+" | ".join(s.replace("|"," / ").replace("\n"," ") for s in (name,"通过" if ok else "待核对",result,criteria))+" |")
        summary.extend(["","下一步为"+status["next"]+"。","", "验收前核实板型、供电、用户源程序、封装与实物连线。交接包含项目说明与代码，外发前请检查内容及许可。"])
        payload={"交接说明.md":"\n".join(summary).encode("utf8")}
        for name in allowed:
            f=folder/name
            if f.is_file():
                if f.resolve()!=f or not f.resolve().is_relative_to(folder):raise ValueError("拒绝打包外部链接")
                payload[name]=f.read_bytes()
        if status["model"]:
            for v in TYPES:
                f=tmp/(v+".csv")
                status["model"].budget.export(f,v)
                payload["materials/"+v+".csv"]=f.read_bytes()
        if (folder/"firmware").exists():
            from .targets import project_board
            b=project_board(folder)
            if b.legacy:
                for name in ("start.c","bench.h","f103.ld"):
                    payload["runtime/"+name]=(BASE/"firmware"/name).read_bytes()
            else:
                from .target_build import shared
                for file in shared(b):
                    if file.name!="sampled.c":payload["runtime/"+file.name]=file.read_bytes()
                payload["交接说明.md"]+=("\n\n## 目标与工具\n\n"+b.name+" · "+b.chip+" · "+b.tool+"\n\n"
                    +b.boundary+" 交接包不含二进制。用同版工作台导入后重建，runtime 仅供查阅，导入不执行。").encode("utf8")
        hashes={k:digest(v) for k,v in payload.items()}
        path=tmp/"review.zip"
        with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED) as z:
            for k,v in payload.items():z.writestr(k,v)
            z.writestr("SHA256.json",json.dumps(hashes,ensure_ascii=False,indent=2))
        with zipfile.ZipFile(path) as z:
            if z.testzip() or not all(digest(z.read(k))==v for k,v in hashes.items()):raise RuntimeError("交接包回读校验失败。")
        move_new(path,zip_path)
    return zip_path
