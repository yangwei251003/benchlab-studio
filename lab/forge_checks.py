"""Shared checks for fresh builds, independent rechecks, and portable handovers."""
from __future__ import annotations
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import forge_firmware as fw, forge_store as db, forge_trial as trial
from .team_link import clean


def slim(report):
    fields=("passed","scenarios","ticks","transactions","checks","sensitive","failed","reads","writes","errors")
    out={k:report[k] for k in fields}
    out["cases"]=[]
    for obj in report["cases"]:
        brief={k:obj[k] for k in ("name","duration","step","checks","error","detects_silence")}
        if obj["error"]:
            brief["last"]=obj.get("trace",[])[-4:]
            brief["failures"]=obj.get("errors",{})
            brief["short"]=obj.get("short",{})
        out["cases"].append(brief)
    return out


def coverage(spec,design,reports):
    """Require actual transactions for each declared bus and sensor address."""
    errors=[]
    touched,observed,ports=Counter(),Counter(),Counter()
    for data in reports:
        touched.update(data["writes"])
        touched.update(data["reads"])
        observed.update(data["endpoints"])
        ports.update(data["calls"])
    early={}
    for t in reports:
        for sample in t["cases"]:
            for facility,first in sample.get("before_start",{}).items():
                early.setdefault(facility,f"{sample['name']} {first['ms']} ms · {first['op']}")
    for facility,evidence in early.items():
        errors.append(f"{facility} 尚未成功初始化就开始通信 · {evidence}")
    for facility in sorted(set(spec["features"])&{"i2c","uart","spi","sd"}):
        if not any(k==facility or k.startswith(facility+":") for k in touched):
            errors.append(f"{facility} 无有效数据传输。请核对两端初始化、接线和正常业务场景。")
    mods={m["id"]:m for m in design["wiring"]["modules"]}
    targets=set()
    for d in spec["devices"]:
        for link in d["links"]:
            key=link
            if link=="i2c":
                addr=mods[d["id"]].get("address")
                if addr is None:
                    errors.append("未声明 I²C 地址 · "+d["id"])
                    continue
                n=int(addr,0) if isinstance(addr,str) else addr
                key=f"i2c:{n:#04x}"
            if not any(k==key or k.startswith(key+":") for k in touched):
                errors.append(d["part"]+" 未观测到有效数据交易 "+key)
            targets.add(key)
    for bus,init,ops in [
        ("i2c","wireBegin",("i2c",)),("uart","serialBegin",("serialRead","serialWrite")),
        ("spi","spiBegin",("transfer",)),("sd","sdMount",("sdRead","sdAppend","sdSize"))]:
        if bus in spec["features"] and (not ports[init] or not any(ports[op] for op in ops)):
            errors.append("未运行声明的 "+bus+" 初始化或数据接口")
    if not any(x["writes"] for x in reports):
        errors.append("应用没有可观测输出。")
    qa,pressure=reports
    if pressure["ticks"]<60 and not pressure["errors"] and not any(
            v["start"]+v["duration"]>=1<<32 for v in pressure["cases"]):
        errors.append("缺少压力序列、接口故障或计时回绕。")
    def sig(report):
        return {v["trace_sha256"] for v in report["cases"] if v.get("trace_sha256")}
    if not sig(pressure)-sig(qa):
        errors.append("压力场景与功能验证交易完全相同。")
    return dict(expected=sorted(targets),transactions=dict(observed),problems=errors,
                early=early,verified_links=sorted(touched))


def compile_source(folder:Path,spec,files,notify,cancel=None):
    """Compile as soon as the last driver has arrived. Cache only in this job."""
    drivers={d["id"]:files[d["id"]] for d in spec["devices"]}
    app=files["app"]
    build=db.strict(folder/"build")
    build.mkdir(exist_ok=True)
    notify("驱动与程序就绪，开始交叉编译")
    try:
        meta,program=fw.compile_target(spec,list(drivers.values()),app,build,notify=notify,cancel=cancel)
    except (ValueError,OSError,RuntimeError,TimeoutError) as exc:
        if cancel and cancel.is_set():
            raise InterruptedError("已暂停") from exc
        return dict(passed=False,stage="build",problems=[clean(exc,folder)[:2800]])
    return dict(stage="compiled",meta=meta,program=program)


def matches(bundle,folder,spec,files):
    if not bundle or bundle["stage"]!="compiled":
        return False
    try:
        want=fw.make_sketch(spec,[files[d["id"]] for d in spec["devices"]],files["app"])
        meta=bundle["meta"]
        return (bundle["program"]==want and meta["fqbn"]==spec["fqbn"] and meta["version"]==spec["version"]
                and all(db.digest(db.bounded(folder,"build/firmware."+ext,48<<20))==meta[key]
                        for ext,key in (("elf","elf_sha256"),("bin","image_sha256"))))
    except (OSError,KeyError,TypeError,ValueError):
        return False


def inspect_approved_pins(folder):
    """Re-check the sealed reports against this installation, without re-signing history."""
    from .forge_pinmap import check
    from .forge_sdk import pin_headers
    db.require(folder)
    meta=db.body(folder,"build/result")
    docs=db.citations(folder,db.body(folder,"research"),["U1"])
    docs.update(pin_headers(meta))
    reports=[db.body(folder,"build/"+name) for name in ("qa","stress")]
    result=check(db.body(folder,"design/wiring"),docs,reports)
    db.require(folder)
    return result


def run(folder:Path,spec,design,files,notify,cancel=None,*,prepared=None,documents=None,early=None):
    def guard():
        if cancel and cancel.is_set():
            raise InterruptedError("已暂停")
    drivers={d["id"]:files[d["id"]] for d in spec["devices"]}
    guard()
    db.write(folder,"code",dict(drivers=drivers,app=files["app"]))
    db.save_text(folder,"使用说明.md",files["docs"])
    for k,path in [("qa","functional"),("stress","stress")]:
        db.save_text(folder,"models/"+path+".lua",files[k])
    build=db.strict(folder/"build")
    compiled=prepared if prepared is not None else compile_source(folder,spec,files,notify,cancel)
    guard()
    if compiled["stage"]!="compiled":
        return compiled
    if not matches(compiled,folder,spec,files):
        raise ValueError("编译内容与交付输入、板型或镜像不一致。请确认工作目录后继续。")
    meta,program=compiled["meta"],compiled["program"]
    db.write(folder,"build/result",meta)
    for fn,src in program.items():
        db.save_text(folder,"firmware/"+fn,src)
    out=dict(passed=False,stage="trial",sha256=meta["image_sha256"],static_ram=meta["static_ram"],
             ram=meta["ram"],flash=meta["flash"],bytes=meta["flash_used"],problems=[])
    notify(f"交叉编译完成 · 核对 {meta['loaded']:,} 个装载字节 · 汇总两套独立模型")
    reports={}
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs={}
        for group in ("qa","stress"):
            if early and group in early:
                script,built,played=early[group]
                if script!=files[group] or built.result() is not compiled:
                    raise ValueError("提前回放与本轮模型或编译批次不符。请重新复测。")
            else:
                played=pool.submit(trial.trial,build,meta,spec,files[group],cancel=cancel)
            jobs[played]=group
        for item in as_completed(jobs):
            guard()
            key=jobs[item]
            try:
                data=item.result()
                reports[key]=data
                db.write(folder,"build/"+key,data)
                out[key]=slim(data)
                out["problems"].extend(key+" · "+s for s in data["failed"][:4])
                if data["passed"] is not True and not data["failed"]:
                    out["problems"].append(key+" 台架未通过，请检查场景输出。")
                if data["scenarios"]<4:
                    out["problems"].append(key+" 需要至少四个场景。")
                notify(("功能" if key=="qa" else "压力")+f" · {data['scenarios']} 组场景 · {data['checks']} 个断言"+
                       ("通过" if data["passed"] else " · 已定位失败"))
            except (OSError,RuntimeError,ValueError,TimeoutError) as exc:
                guard()
                out["problems"].append(key+" · "+clean(exc,folder)[:850])
    if len(reports)==2:
        out["coverage"]=coverage(spec,design,[reports["qa"],reports["stress"]])
        out["problems"].extend(out["coverage"]["problems"])
        from .forge_pinmap import check as check_pins
        from .forge_sdk import pin_headers
        evidence=dict(documents or {})
        evidence.update(pin_headers(meta))
        pins=out["pins"]=check_pins(design["wiring"],evidence,list(reports.values()))
        out["problems"].extend("引脚 · "+s for s in pins["problems"])
        notify(f"接线交叉核验 · {len(pins['verified'])} 项一致，{len(pins['pending'])} 项待核，{len(pins['problems'])} 项冲突")
    out["passed"]=len(reports)==2 and not out["problems"]
    return out


def report(spec,design,result,review,documents,meta=None):
    rows=[f"# {spec['title']} · 软件验收","",spec["official_name"]+" · "+spec["fqbn"]+" @ "+spec["version"],
          "",review["assessment"],"","## 记录","",f"- BIN 文件 SHA-256 为 {result['sha256']}",
          f"- 镜像 {result['bytes']:,} 字节。静态 RAM 与保留区范围 {result['static_ram']:,} 字节，上限 {result['ram']:,} 字节。",
          "", "| 组别 | 场景 | 断言 | 调度 | 事务 | 静默反例被识别 |","|---|---:|---:|---:|---:|---:|"]
    for k,section in [("qa","独立功能"),("stress","压力")]:
        row=result[k]
        rows.append("| "+section+" | "+" | ".join(str(row[f]) for f in ("scenarios","checks","ticks","transactions","sensitive"))+" |")
    if meta:
        rows+=["","## 构建环境","",f"- 工具 Arduino CLI {meta['cli']} · 芯片 {meta['mcu']}",
               f"- 板包 SHA-256 为 {meta['source_sha256']}",f"- ELF SHA-256 为 {meta['elf_sha256']}"]
        for path,digest in meta.get("pin_headers",{}).items():
            rows.append(f"- 引脚定义 {path} · {digest}")
        for lib in [*meta["tools"],*meta["libraries"]]:
            rows.append(f"- {lib['name']} {lib['version']} · {lib['sha256']}")
    pins=result.get("pins")
    if pins:
        rows+=["","## 接线核对",""]
        for k,label in [("verified","一致"),("pending","待核"),("problems","冲突")]:
            rows.extend(f"- {label} · {v}" for v in pins[k])
        if not any(pins.values()):
            rows.append("未发现能自动核对的默认引脚。需逐一查原厂引脚表。")
    rows+=["","## 审查结论","",*["- "+v for v in review["findings"]],"","## 现场验证","",
           "在目标指令级执行应用和驱动，通过端口回调模拟总线、存储和时钟。未模拟上电启动、板卡运行库、物理边沿、载荷、真实电流和机械结构。静默反例关闭固件输出，核对结束断言能否发现异常。需另做现场测量。","",
           *["- "+v for v in review["field"]],"","## 资料与版本",""]
    for rid,meta in documents.items():
        rows.extend([f"- {rid} · {meta['title']}",f"  {meta['url']}",f"  SHA-256 {meta['sha256']}"])
    return "\n".join(rows)+"\n"
