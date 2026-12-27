"""Compare operator measurements against explicit criteria. Not a hardware interface."""
from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path
import re
from .assembly import Model, TYPES
from .evidence import check, hardware_status, revision
from .hardware import digest, stamp
from .workspace import read_json, save_json

HEADER=["检查项","单位","下限","上限","实测值"]


def validate_checks(data):
    if not isinstance(data,list) or not 1<=len(data)<=80:
        raise ValueError("请设置 1–80 个量化检查项。")
    seen=set()
    for item in data:
        if not isinstance(item,dict) or set(item)!={"name","unit","low","high"}:
            raise ValueError("每项需要 name、unit、low、high。")
        for k in ("name","unit"):
            s=item[k]
            if not isinstance(s,str) or not re.fullmatch(r"[\w%°Ωμ][\w .·%/°Ωμ()（）-]{0,63}",s):
                raise ValueError("检查名和单位请用简短纯文本。")
        if item["name"] in seen:raise ValueError("检查项重名。")
        seen.add(item["name"])
        if any(type(item[k]) not in (int,float) or not -1e18<=item[k]<=1e18 for k in ("low","high")) or item["low"]>item["high"]:
            raise ValueError("请核对上下限和数量级。")
    return data


def checks(folder):
    result=[]
    info=read_json(folder/"project.json")
    if info["kind"]=="passive":
        d=read_json(folder/"circuit.json")
        if d.get("type")=="divider":
            from .fixture import sweep
            voltage=d["mv"]/1000
            out=sweep(d)["vout"]
            result.extend([dict(name="实测输入电压",unit="V",low=round(voltage*.99,10),high=round(voltage*1.01,10)),
                           dict(name="分压点电压",unit="V",low=round(out*.95,10),high=round(out*1.05,10))])
        elif d.get("type")=="harness":
            from .harness import projection
            for net in projection(d):
                result.append(dict(name=f"{net} 裸板同网逐点导通",unit="通过填1",low=1,high=1))
            result.append(dict(name="裸板所有异网互相绝缘",unit="通过填1",low=1,high=1))
        elif d.get("type")=="rc":
            t=d["r"]*d["nf"]*1e-6
            result.append(dict(name="阶跃达 63.2% 所需时间",unit="ms",low=round(.9*t,10),high=round(1.1*t,10)))
    elif info["kind"]=="controller":
        d=read_json(folder/"circuit.json")
        for i,s in enumerate(d["states"]):
            mask=sum(1<<k for k in s["on"])
            result.append(dict(name=f"{i+1} {s['label']} 亮灯掩码",unit="码",low=mask,high=mask))
            if s["when"]=="after":
                # Teaching acceptance band, not the MCU clock tolerance.
                n=s["value"];delta=max(.1*n,10)
                result.append(dict(name=f"{i+1} 持续时间",unit="ms",low=max(1,n-delta),high=n+delta))
    elif info["kind"]=="tag":
        for name in ("正常读取身份","不接标签能报错","不匹配编号不误认"):
            result.append(dict(name=name,unit="通过填1",low=1,high=1))
    elif info["kind"]=="agv":
        for name in ("正常返回 H 站","站码与任务一致","停障响应","急停后输出关闭"):
            result.append(dict(name=name,unit="通过填1",low=1,high=1))
    elif info["kind"]=="generic" and (folder/"io.json").is_file():
        from .io_plan import normalize,io_checks
        result.extend(io_checks(normalize(read_json(folder/"io.json"))))
    extra=folder/"checks.json"
    if extra.exists():result.extend(validate_checks(read_json(extra)))
    return validate_checks(result) if result else []


def template(folder):
    rows=checks(folder)
    if not rows:raise ValueError("当前工程需要先定义 checks.json 数值检查项。")
    path=folder/"exports"/("实测空表-"+stamp()+".csv")
    path.parent.mkdir(exist_ok=True)
    with path.open("x",encoding="utf-8-sig",newline="") as out:
        writer=csv.writer(out)
        writer.writerow(HEADER)
        for r in rows:writer.writerow([r["name"],r["unit"],r["low"],r["high"],""])
    return path


def evaluate(plan,raw):
    validate_checks(plan)
    if not raw or len(raw)>65536:raise ValueError("只接受小于 64 KiB 的 UTF-8 CSV。")
    try:
        rows=list(csv.reader(io.StringIO(raw.decode("utf-8-sig")),strict=True))
    except (UnicodeDecodeError,csv.Error) as e:raise ValueError("请用模板并保存为 UTF-8 CSV。") from e
    if not rows or rows[0]!=HEADER or len(rows)!=len(plan)+1:
        raise ValueError("表头或项目数不符。请按当前工程重新生成实测空表。")
    tests=[]
    for i,(r,expect) in enumerate(zip(rows[1:],plan),2):
        if len(r)!=5 or r[:2]!=[expect["name"],expect["unit"]]:
            raise ValueError(f"第 {i} 行项目名或单位改变。只填写实测值一栏。")
        try:lo,hi,value=map(float,r[2:])
        except ValueError:raise ValueError(f"第 {i} 行缺少有效实测数值。")
        if lo!=expect["low"] or hi!=expect["high"] or not math.isfinite(value):
            raise ValueError(f"第 {i} 行上下限变化或数值无效。")
        tests.append(dict(**expect,value=value,ok=lo<=value<=hi))
    return tests


def compare_file(folder,file):
    path=Path(file)
    if path.stat().st_size>65536:raise ValueError("实测表过大。")
    raw=path.read_bytes()
    rows=evaluate(checks(folder),raw)
    return dict(at=stamp(),source="operator-csv",revision=revision(folder),rows=rows,
                accepted=all(t["ok"] for t in rows),file_sha256=digest(raw))


def describe(results):
    count=sum(t["ok"] for t in results["rows"])
    lines=[f"录入数据符合范围 {count} / {len(results['rows'])} 项"]
    for r in results["rows"]:
        lines.append(f"{'符合' if r['ok'] else '超限'}    {r['name']}    {r['value']:g} {r['unit']}    要求 {r['low']:g} – {r['high']:g}")
    lines.append("数据来自手工导入，软件只核对所列数值，无法核实采集过程。")
    return "\n".join(lines)


def requirements(folder,variant):
    if variant not in TYPES:raise ValueError("请选择装配版型。")
    if not check(folder)[0]:raise ValueError("需先通过当前版本的软件验证。可先保存实测对比。")
    model=Model(folder)
    if set(model.active(variant))!=model.done(variant):
        raise ValueError("请先在逐线装配核实并勾完当前版型的接线。")
    info=read_json(folder/"project.json")
    observed=""
    if info["kind"]!="passive":
        from .targets import project_board
        target=project_board(folder)
        if not target.legacy:
            # Bind operator evidence to an exact image. It never creates a readback
            # receipt and is always labelled as an external manual confirmation.
            return "operator:"+target.key+":"+digest((folder/"build/app.bin").read_bytes())
        if not hardware_status(folder).startswith("写入与心跳已读回"):
            raise ValueError("当前版本还没有真实写入校验和运行心跳。")
        observed=read_json(folder/"data/readback.json")["at"]
    if info["kind"]=="agv":
        from .guide import CHECKS
        done=read_json(folder/"field-check.json",{}).get(model.key+"-"+variant,[])
        if set(done)!=set(range(len(CHECKS))):
            raise ValueError("需核对车辆指南的全部现场项目。")
    return observed


def record(folder,data,variant,note,confirm=False):
    if data["revision"]!=revision(folder):raise ValueError("工程已修改。请按最新版本重新测量。")
    if not 3<=len(note.strip())<=3000:raise ValueError("请补充测量条件、仪器或实际现象。")
    if variant not in TYPES:raise ValueError("请选择装配版型。")
    live=""
    if confirm:
        if not data["accepted"]:raise ValueError("表中存有超限值。可保存为排错记录。")
        live=requirements(folder,variant)
    item=dict(data,variant=variant,note=note.strip(),confirmed=confirm,hardware_at=live)
    path=folder/"data/field-results.json"
    rows=read_json(path,[])
    rows.append(item)
    save_json(path,rows)
    return item


def conclusion(folder):
    """Manual attestation is identified separately and is never produced by simulation."""
    try:
        entries=read_json(folder/"data/field-results.json",[])
        if not entries:return False,""
        r=entries[-1]
        if r["revision"]!=revision(folder):return False,"旧版本实测表待重测"
        if not r.get("confirmed") or not r.get("accepted"):return False,"已存对比记录，待复核"
        if r["source"]!="operator-csv" or r.get("hardware_at")!=requirements(folder,r["variant"]):return False,"现场记录待复核"
        plan=checks(folder)
        if not plan or len(r["rows"])!=len(plan):return False,"现场项目待复核"
        for limits,data in zip(plan,r["rows"]):
            if any(limits[k]!=data[k] for k in limits) or not limits["low"]<=data["value"]<=limits["high"]:
                return False,"范围待复核"
        manual=" · 外部工具，工作台未读回" if str(r["hardware_at"]).startswith("operator:") else ""
        return True,TYPES[r["variant"]]+" · 操作者已确认 "+str(len(plan))+" 项"+manual
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OSError):
        return False,"现场记录待复核"
