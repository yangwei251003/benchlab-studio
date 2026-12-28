"""Read-only handovers. Byte integrity is distinct from trust and engineering sign-off."""
from __future__ import annotations

import json
from pathlib import Path
import re
import stat
import tempfile
import zipfile

from . import forge_checks as checks, forge_contract as c, forge_store as db, forge_firmware as fw
from . import forge_sdk as sdk
from .config import HOME, ensure_home
from .fsops import move_new
from .hardware import stamp

INDEX="benchlab-hardware.json"
MODELS={"qa":"models/functional.lua","stress":"models/stress.lua"}
CODE=("code.json","route.json","contract.json","references.json",*MODELS.values(),
      "使用说明.md","验收报告.md",*("firmware/"+name for name in fw.SKETCH))
FIRMWARE=("firmware.bin","安装须知.txt")
HEX="firmware.hex"
LIMIT=12<<20


def _json(value):
    return (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()


def _log_identity(report):
    return [dict(name=v["name"],start=v["start"],duration=v["duration"],step=v["step"],
                 sha256=v["trace_sha256"],checks=v["checks"],ticks=v["ticks"],transactions=v["transactions"],
                 silence=v["detects_silence"],files={k:f["sha256"] for k,f in v["files"].items()})
            for v in report["cases"]]


def proof(folder):
    r=db.body(folder,"build/result")
    return dict(fqbn=r["fqbn"],version=r["version"],sha256=r["image_sha256"],
                cli=r["cli_sha256"],core=r["source_sha256"],
                libraries=[t["sha256"] for t in r["libraries"]],
                **{key:_log_identity(db.body(folder,"build/"+key)) for key in MODELS})


def _source(folder):
    research=db.body(folder,"research")
    citations={k:{f:row[f] for f in ("title","sha256","url")} for k,row in research["documents"].items()}
    notes={k:dict(summary=n["summary"],facts=[{f:v[f] for f in ("id","page","fact")} for v in n["facts"]])
           for k,n in research["notes"].items()}
    data={n:db.bounded(folder,n,LIMIT) for n in CODE if n!="references.json"}
    data["references.json"]=_json(dict(documents=citations,notes=notes))
    # No raw prompts, incoming attachments, project-local identifiers, model
    # messages, ELF, SDK, device readback, vendor pages or executable HTML.
    route=db.body(folder,"route")
    for v in route["devices"]:
        v["reuse"]=""
    data["route.json"]=_json(route)
    return data


def _package(folder,firmware):
    db.require(folder)
    p=proof(folder)
    if firmware:
        message=f"""BenchLab Studio · 目标固件
只适用 {p['fqbn']} · {p['version']}
BIN SHA-256  {p['sha256']}
软件验证有范围限制。未连接或写入设备，未验证上电启动、接线与物理性能。
按原厂正常上传流程核实硬件版本、启动程序、地址与板卡选项，先备份。
预留引导区和目标偏移必须匹配。不要直接覆盖整片 Flash 或跨板烧录。
"""
        data={"firmware.bin":db.bounded(folder,"build/firmware.bin",LIMIT),"安装须知.txt":message.encode()}
        if p["fqbn"].startswith("arduino:avr:"):
            from .forge_avr import ihex
            data[HEX]=ihex(data["firmware.bin"])
    else:
        data=_source(folder)
    db.require(folder)
    index=dict(format="BenchLab-Hardware/1",abi=fw.ABI,physical=False,kind="image" if firmware else "source",
               expected=p,files={k:db.digest(b) for k,b in data.items()})
    data[INDEX]=_json(index)
    return data


def _read(path):
    path=db.strict(path)
    if path.stat().st_size>LIMIT+65536:
        raise ValueError("交接包过大。")
    try:
        with zipfile.ZipFile(path) as z:
            parts=z.infolist()
            if len(parts)>len(CODE)+1 or sum(f.file_size for f in parts)>LIMIT:
                raise ValueError("包内文件过多或体积过大。")
            data={}
            for f in parts:
                name=f.filename
                if (name not in (INDEX,*CODE,*FIRMWARE,HEX) or name!=f.orig_filename or name in data
                    or f.flag_bits&1 or f.compress_type not in (0,8)
                    or stat.S_IFMT(f.external_attr>>16) not in (0,stat.S_IFREG)):
                    raise ValueError("拒绝额外文件、重名、特殊条目或加密条目。")
                data[name]=z.read(f)
        info=c.decode(data[INDEX].decode("utf8"))
        if (info["format"]!="BenchLab-Hardware/1" or info["abi"]!=fw.ABI or info["physical"] is not False
            or info["kind"] not in ("source","image") or not isinstance(info["expected"],dict)):
            raise ValueError("开放硬件交接格式或接口版本不符。")
        required=CODE if info["kind"]=="source" else FIRMWARE
        if info["kind"]=="image" and str(info["expected"]["fqbn"]).startswith("arduino:avr:"):
            from .forge_avr import ihex
            required=(*FIRMWARE,HEX)
            if data[HEX]!=ihex(data["firmware.bin"]):
                raise ValueError("AVR HEX 与目标 BIN 不一致。")
        if (set(data)!={INDEX,*required} or {n:db.digest(data[n]) for n in required}!=info["files"]):
            raise ValueError("交接包内容不完整或摘要不一致。")
        if "firmware.bin" in data and info["files"]["firmware.bin"]!=info["expected"]["sha256"]:
            raise ValueError("目标固件摘要不符。")
        return info,data
    except (UnicodeError,zipfile.BadZipFile,KeyError,IndexError,TypeError,RuntimeError,RecursionError,
            NotImplementedError,OverflowError,EOFError) as exc:
        raise ValueError("不能读取开放硬件包，请检查版本和完整性。") from exc


def compare(folder,path,*,firmware=False):
    _,data=_read(path)
    if _package(folder,firmware)!=data:
        raise ValueError("交接包与本机签核版本不一致。")
    return dict(file=str(path),sha256=db.digest(data[INDEX]),verified=True,physical=False)


def export(folder,path:Path,*,firmware=False):
    path=db.strict(path)
    if path.suffix.lower()!=".zip":
        raise ValueError("请用新的 ZIP 文件名。")
    path.parent.mkdir(parents=True,exist_ok=True)
    data=_package(folder,firmware)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staged=Path(temp)/"checked.zip"
        with zipfile.ZipFile(staged,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for k,v in data.items():
                info=zipfile.ZipInfo(k,(2025,1,1,0,0,0))
                info.compress_type=zipfile.ZIP_DEFLATED
                z.writestr(info,v)
        compare(folder,staged,firmware=firmware)
        move_new(staged,path)
    return path


def _inputs(data):
    def obj(name):
        return c.decode(data[name+".json"].decode("utf8"))
    try:
        raw=obj("route")
        board=raw["fqbn"]
        expected=obj("benchlab-hardware")["expected"]
        if (not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][a-zA-Z0-9_.-]+)?",raw["version"])
                or expected["fqbn"]!=board or expected["version"]!=raw["version"]):
            raise ValueError("板型或核心版本不匹配。")
        spec=c.route(raw,{board:dict(name=raw["official_name"],version=raw["version"])},{})
        if spec!=raw:
            raise ValueError("板卡声明不一致。")
        design=c.plan(obj("contract"),spec,obj("references")["notes"])
        if design!=obj("contract"):
            raise ValueError("网络、预算或接口记录不匹配。")
        code=obj("code")
        drivers=code["drivers"]
        if set(drivers)!={v["id"] for v in spec["devices"]}:
            raise ValueError("缺失或冗余的驱动。")
        program=fw.make_sketch(spec,[drivers[v["id"]] for v in spec["devices"]],code["app"])
        if any(data["firmware/"+n]!=s.encode() for n,s in program.items()):
            raise ValueError("固件源文件与受支持的构建模板不匹配。")
        files={**drivers,"app":code["app"],"docs":data["使用说明.md"].decode("utf8"),
               **{k:data[n].decode("utf8") for k,n in MODELS.items()}}
        return spec,design,files,expected
    except (TypeError,KeyError,AttributeError,IndexError,RecursionError,UnicodeError,OverflowError) as exc:
        raise ValueError("交接文档缺字段或格式不正确。") from exc


def received(folder):
    return (folder/"handover"/INDEX).is_file()


def _received(folder):
    payload={k:db.bounded(folder,"handover/"+k,LIMIT) for k in (INDEX,*CODE)}
    manifest=c.decode(payload[INDEX].decode("utf8"))
    if (db.body(folder,"forge").get("handover")!=db.digest(payload[INDEX]) or
            {k:db.digest(payload[k]) for k in CODE}!=manifest.get("files")):
        raise ValueError("导入的交接文件已变化。请重新导入或另建修订工程。")
    return _inputs(payload)


def restore(file,home=HOME):
    info,data=_read(file)
    if info["kind"]!="source":
        raise ValueError("只能导入工程交接包。固件包可在原工程核对，不执行设备操作。")
    spec,design,_,_=_inputs(data)
    home=db.strict(ensure_home(Path(home)))
    parent=db.strict(home/"projects")
    seq=max((int(p.name) for p in parent.iterdir() if p.name.isdecimal() and len(p.name)<9),default=0)
    dest=parent/f"{seq+1:03d}"
    with tempfile.TemporaryDirectory(dir=home) as td:
        stage=Path(td)/"new"
        (stage/"handover").mkdir(parents=True)
        for k,b in data.items():
            f=stage/"handover"/k
            f.parent.mkdir(exist_ok=True)
            f.write_bytes(b)
        # Display only locally validated, passive information. No imported
        # executable, journal or trusted project state is ever created.
        goal=spec["title"]+"\n"+spec["board"]+" · "+"、".join(d["part"] for d in spec["devices"])
        goal+="\n"+"\n".join(design["requirements"])
        db.write(stage,"project",dict(version=4,kind="forge",name="交接 · "+spec["title"],goal=goal,
                                     target=spec["official_name"]+" · "+spec["version"]))
        db.write(stage,"forge",dict(schema=1,request=goal,created=stamp(),preferred="",
                                   handover=db.digest(data[INDEX])))
        db.write(stage,"route",spec)
        db.write(stage,"contract",design)
        _received(stage)
        move_new(stage,dest)
    return dest


def retest(folder,*,notify=lambda s:None,cancel=None,online=False):
    folder=db.strict(folder)
    transfer=received(folder)
    if transfer:
        spec,design,files,expected=_received(folder)
    else:
        data=_package(folder,False)
        spec,design,files,expected=_inputs(data)
    if online:
        notify("按已核对的准确板型与版本获取依赖")
        sdk.ensure(spec["fqbn"],spec["version"],libs=("SD",) if "sd" in spec["features"] else (),
                   online=True,notify=notify,cancel=cancel)
        if spec["fqbn"].startswith("arduino:avr:"):
            from . import forge_avr
            forge_avr.ensure(notify)
    with tempfile.TemporaryDirectory(prefix="benchlab-retest-") as temp:
        target=Path(temp)
        papers={} if transfer else db.citations(folder,db.body(folder,"research"),["U1"])
        result=checks.run(target,spec,design,files,notify,cancel,documents=papers)
        if not result["passed"]:
            raise ValueError("独立复测未通过。"+" / ".join(result["problems"])[:1250])
        current=proof(target)
        if expected!=current:
            fields=sorted(k for k in set(expected)|set(current) if expected.get(k)!=current.get(k))
            raise ValueError("复现结果与参考不一致，核对版本、生成时间常量与事件顺序。差异项 "+"、".join(fields))
        if transfer:
            _received(folder)
        else:
            db.require(folder)
    return dict(sha256=current["sha256"],reproduced=True,physical=False,origin_approved=not transfer,
                pins=result.get("pins"),
                cases=sum(len(current[k]) for k in MODELS),
                transactions=sum(result[k]["transactions"] for k in MODELS),
                checks=sum(result[k]["checks"] for k in MODELS))


def command(folder,args):
    action=args.command
    out=dict(id=folder.name,physical=False)
    if action=="status":
        valid,why=db.verified(folder)
        return dict(out,kind="forge",valid=valid,received=received(folder),reason=why,
                    project=db.body(folder,"project"),board=db.body(folder,"route"))
    if action=="verify":
        return {**out,**retest(folder,online=getattr(args,"online",False))}
    if action=="report":
        from .forge_report import render
        db.save_text(folder,"exports/trace.html",render(folder,replay=True))
        return dict(out,file=str(folder/"exports/trace.html"))
    if action in ("export","firmware"):
        if getattr(args,"note",None):
            raise ValueError("开放硬件交接包采用固定清单。请单独交接额外说明。")
        if getattr(args,"check",None):
            return {**out,**compare(folder,args.check,firmware=action=="firmware")}
        name="Firmware" if action=="firmware" else "OpenHardware"
        directory=db.strict(folder/"exports")
        for i in range(1,1001):
            path=directory/f"{name}-{folder.name}-{i:03}.zip"
            if not path.exists():
                return dict(out,file=str(export(folder,path,firmware=action=="firmware")))
        raise ValueError("请整理导出目录。")
    raise ValueError("请通过项目库的修订入口重新设计硬件。")
