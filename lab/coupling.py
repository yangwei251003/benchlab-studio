"""Replay a verified GPIO or Thevenin step into a verified RC project.

Purely numerical. No physical circuit is connected, reconfigured or certified.
"""
from __future__ import annotations

import bisect
import csv
import json
import math
from pathlib import Path

from .config import BASE
from .evidence import check,revision
from .hardware import digest,stamp
from .workspace import read_json,save_json


def ports(home,record):
    from .systems import reference,validate
    validate(home,record)
    sources={};targets={}
    for member in record["members"]:
        try:
            k=member["id"];folder=reference(home,k)
            if not check(folder)[0]:continue
            d=read_json(folder/"circuit.json",{})
            name=read_json(folder/"project.json")["name"][:18]
            if d.get("type")=="controller":
                for i,led in enumerate(d["outputs"]):
                    sources[k+"."+led["pin"]]=f'{k} · {name} · {led["pin"]} {led["label"]}'
            if d.get("type")=="divider":sources[k+".OUT"]=k+" · "+name+" · OUT"
            if d.get("type")=="rc":targets[k]=k+" · "+name+" · IN"
        except (ValueError,KeyError,TypeError,OSError):continue
    return sources,targets


def response(edges,tau,end):
    """Piecewise-constant source. Preserve transitions and sample near each time constant."""
    if not edges or tau<=0 or end<=0 or edges[0][0]!=0:raise ValueError("输入时序或时间常数无效。")
    changes=[p[0] for p in edges]
    grid={i*end/800 for i in range(801)}
    ys=[0.]
    step=None
    for i,(t,value) in enumerate(edges):
        if not math.isfinite(t+value) or t>end or value<0:raise ValueError("输入超出范围。")
        if i:
            prev,u=edges[i-1]
            if t<=prev:raise ValueError("信号采样时刻必须递增。")
            ys.append(ys[-1]+(u-ys[-1])*(-math.expm1(-(t-prev)/tau)))
        duration=(changes[i+1] if i+1<len(edges) else end)-t
        if step is None and value>ys[-1] and duration>0:step=(t,min(t+5*tau,t+duration))
        for j in range(121):
            x=t+j*min(5*tau,duration)/120
            if t<=x<=end:grid.add(x)
        for r in (0,1,2,3,5):
            if r*tau<=duration:grid.add(t+r*tau)
    high=max(y for t,y in edges)
    rows=[]
    for x in sorted(grid):
        i=bisect.bisect_right(changes,x)-1
        t,v=edges[i];ratio=(x-t)/tau
        y=v+(ys[i]-v)*math.exp(-ratio)
        if not math.isfinite(y) or y < -1e-9 or y>high+1e-9:raise ValueError("输出超出理想无源模型范围。")
        rows.append([x,v,y])
    return rows,step


def simulate(home,record,source,sink):
    from .systems import reference
    sources,sinks=ports(home,record)
    if source not in sources or sink not in sinks:
        raise ValueError("请先验证一个控制器或分压工程，以及一块 RC 低通板，并将二者加入同一系统。")
    key,pin=source.split(".")
    start=reference(home,key);finish=reference(home,sink)
    codes=[revision(start),revision(finish)]
    d=read_json(start/"circuit.json");load=read_json(finish/"circuit.json")
    frames=read_json(start/"build/simulation.json")
    if pin=="OUT":
        # Thevenin equivalent of the entire divider including its own optional load.
        resistance=1/(1/d["top"]+1/d["bottom"]+(1/d["load"] if d["load"] else 0))
        vout=d["mv"]/1000*resistance/d["top"]
        if abs(frames["vout"]-vout)>1e-9:raise ValueError("分压模型与原始直流扫描不一致。")
        inputs=[[0.,vout]]
        model="分压网络按含负载的戴维南等效阶跃处理，输入曲线为等效源电压。"
    else:
        resistance=0
        pos=next(i for i,o in enumerate(d["outputs"]) if o["pin"]==pin)
        inputs=[]
        for t,_,_,bits in frames["frames"]:
            target=3.3 if bits&(1<<pos) else 0.
            if not inputs or inputs[-1][1]!=target:inputs.append([t,target])
        model="来自已验证的 ARM 引脚时序，按理想 0 / 3.3 V 电压源保持至下一帧。"
    tau=(resistance+load["r"])*load["nf"]*1e-6
    end=5*tau if pin=="OUT" else max(frames["clock_ms"],inputs[-1][0]+max(10.,5*tau))
    rows,focus=response(inputs,tau,end)
    if not (check(start)[0] and check(finish)[0]) or codes!=[revision(start),revision(finish)]:
        raise ValueError("子项目在模拟时发生了变化，请先重新验证。")
    fingerprint=[record,source,sink,codes,inputs,end,digest(Path(__file__).read_bytes())]
    binding=digest(json.dumps(fingerprint,sort_keys=True).encode())
    top=max(s[2] for s in rows)
    return dict(source=source,sink=sink,name=sources[source]+"  →  "+sinks[sink],
                detail=model+" 电容初值为零，输出按高阻测量。仅仿真，不能据此直接连接板卡。",
                summary=f"{source} → {sink}.IN    ·    τ {tau:.5g} ms    ·    峰值 {top:.5g} V",
                tau_ms=tau,rs_ohm=resistance,high_V=top,rows=rows,focus=focus,binding=binding)


def save(home,record,result):
    current=simulate(home,record,result["source"],result["sink"])
    if current["binding"]!=result["binding"]:raise ValueError("输入已变化，请重新执行联动仿真。")
    path=home/"systems/links"/(record["id"]+".json")
    meta={k:current[k] for k in ("binding","source","sink")}
    if path.exists():save_json(path.parent/"revisions"/(record["id"]+"-"+stamp()+".json"),read_json(path))
    save_json(path,dict(meta,at=stamp(),type="virtual"))
    return path


def latest(home,record):
    from .systems import validate
    validate(home,record)
    path=home/"systems/links"/(record["id"]+".json")
    if not path.exists():return None,""
    try:
        item=read_json(path)
        data=simulate(home,record,item["source"],item["sink"])
        if item["type"]=="virtual" and item["binding"]==data["binding"]:return data,data["summary"]
    except (ValueError,TypeError,KeyError,OSError,IndexError,AttributeError):pass
    return None,"联动仿真已过期，请先核对各子项目，再重新选择端口。"


def export_to(folder,record,data):
    path=folder/"联动仿真.csv"
    with path.open("x",encoding="utf-8-sig",newline="") as out:
        w=csv.writer(out)
        w.writerow(["time_ms","equivalent_input_V","capacitor_V"])
        w.writerows(data["rows"])
    return path
