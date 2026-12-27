"""Optional independent, reproducible software checks on an already verified project."""
from __future__ import annotations
from pathlib import Path
import itertools
import json
import math
import random
import sys

from .config import BASE, PYTHON
from .hardware import stamp,digest,run as invoke
from .workspace import read_json,save_json
from .evidence import check,revision,fingerprint


def samples(d):
    """Another implementation of the state machine, driven by seeded bursts."""
    rng=random.Random(811)
    rows=[]
    state=held=0
    kind=d["input"]["kind"]
    choices={0,1,4095,2048}
    for step in d["states"]:
        if step["when"] in ("above","below"):
            choices.update(max(0,min(4095,step["value"]+k)) for k in (-1,0,1))
    while len(rows)<2600:
        val=(0 if kind=="none" else rng.randrange(2) if kind=="button" else rng.choice(sorted(choices)))
        for _ in range(rng.choice([1,2,5,11,30,75])):
            rows.append((state,val))
            s=d["states"][state];cond,n=s["when"],s["value"]
            if cond in ("above","below"):
                advance=(val>=n if cond=="above" else val<=n)
            else:
                active=cond=="after" or val==(1 if cond=="pressed" else 0)
                held=held+1 if active else 0
                advance=held*10>=n
            if advance:
                state=s["goto"];held=0
    return rows


def tolerances(spec):
    """Illustrative tolerances only, independent of any particular purchased part."""
    if spec["type"]=="divider":
        loaded=spec["load"]
        values=[]
        factors=(.95,1.,1.05)
        for r1,r2,r3 in itertools.product(factors,factors,factors if loaded else (1.,)):
            a,b,load=spec["top"]*r1,spec["bottom"]*r2,loaded*r3 if loaded else None
            r=b if not load else b*load/(b+load)
            voltage=spec["mv"]*.001*r/(a+r)
            if not math.isclose((spec["mv"]*.001-voltage)/a,voltage/b+(voltage/load if load else 0),abs_tol=1e-11):
                raise ValueError("容差扰动下支路电流不守恒。")
            values.append(voltage)
        return f"分压网络 · 示例电阻 ±5% 的 {len(values)} 组组合，输出 {min(values):.5g}–{max(values):.5g} V，支路电流守恒。"
    if spec["type"]=="rc":
        values=[]
        for a,b in itertools.product((.95,1.,1.05),(.90,1.,1.10)):
            tau=spec["r"]*a*spec["nf"]*b*1e-9
            fc=1/(2*math.pi*tau)
            values.append(fc)
            for ratio in (.01,.1,1,10,100):
                response=1/(1+complex(0,2*math.pi*ratio*fc*tau))
                if abs(abs(response)**2-1/(1+ratio**2))>1e-9:raise ValueError("滤波器容差扫描不符。")
        return f"RC · 示例电阻 ±5%、电容 ±10% 的 45 个频响点，截止频率 {min(values):.5g}–{max(values):.5g} Hz。"
    if spec["type"]!="harness":raise ValueError("尚未适配这种无源项目。")
    from .harness import projection
    nets=projection(spec)
    groups=[len(points) for points in nets.values()]
    # Compare two simultaneous disconnections with their ideal pairwise signature.
    points=[(key,v[1]) for key,values in nets.items() for v in values]
    changes=hidden=0
    for (a,j),(b,k) in itertools.combinations(points,2):
        n=(len(nets[a])-1)+(len(nets[b])-1)-int(a==b)
        if n!=sum(int(n0==n1 and (i0 in (j,k) or i1 in (j,k))) for (n0,i0),(n1,i1)
                  in itertools.combinations(points,2)):
            raise ValueError("端点失联组合复核失败。")
        changes+=1
        if n==0:hidden+=1
    return f"无源转接 · {len(groups)} 个网络，双端同时断开 {changes} 种组合，理想差分通断矩阵不可见 {hidden} 种。"


def explore(p):
    kind=read_json(p/"project.json")["kind"]
    if kind=="passive":return tolerances(read_json(p/"circuit.json"))
    data=(p/"build/app.bin").read_bytes()
    if kind=="controller":
        from .fixture import simulate
        d=read_json(p/"circuit.json")
        frames,events=simulate(data,d,stimulus=samples(d))
        return f"控制器 · 突发与边界激励 {len(frames)} 帧，逐帧核对程序状态和输出掩码，观察到 {len(events)} 段状态。"
    if kind=="tag":
        from .sim import simulate
        for i in range(16):
            seq=bytes([0x28]+[(i+z*41)*17%256 for z in range(6)])
            for mode,want in (("valid",5),("crc",2)):
                if simulate(data,mode,serial=seq)["state"]!=want:raise ValueError(f"第 {i+1} 组虚拟标签判定不符。")
        return "单总线 · 16 组不同序列各跑正常和校验错误分支，32 次复位读回正确。"
    if kind=="agv":
        from .agv import World
        model=World(p)
        checks=0
        for n in (40,83,121,160,207):
            for signal in ("stop","adc","limit","block"):
                model.reset();model.key()
                for _ in range(n):model.step()
                if model.stats["fault"]:raise ValueError("注入前已触发其他故障。")
                model.signals.add(signal)
                if not model.until(lambda s:s["blocked"] if signal=="block" else s["fault"],65):
                    raise ValueError(f"第 {n} 拍注入 {signal} 未在限制时间内联锁。")
                if model.stats["left"] or model.stats["right"]:raise ValueError(f"{signal} 时轮速指令未归零。")
                checks+=1
        return f"移动控制 · 启动后五个时刻交叉注入停止、ADC、限位冲突和障碍，{checks} 次均检测到保护及轮速指令归零。"
    raise ValueError("没有匹配的独立复测模型。请在开放式工程补全 I/O、程序与验收用例。")


def engine():
    return fingerprint(BASE,["lab/challenge.py","lab/blackbox.py","lab/acceptance.py"])


def current(p):
    record=read_json(p/"build/challenge.json",{})
    if (record and (p/"build/receipt.json").is_file() and record.get("revision")==revision(p)
        and record.get("engine")==engine() and record.get("receipt")==digest((p/"build/receipt.json").read_bytes())):
        return record
    return {}


def run(p):
    p=Path(p).resolve()
    valid,why=check(p)
    if not valid:raise ValueError("请先完成当前版本的软件验证。"+why)
    before=revision(p)
    receipt=digest((p/"build/receipt.json").read_bytes())
    record=dict(revision=before,receipt=receipt,engine=engine(),at=stamp(),status="running")
    dest=p/"build/challenge.json"
    if dest.resolve()!=dest:raise ValueError("拒绝经链接写入。")
    def put():
        if (not check(p)[0] or before!=revision(p) or receipt!=digest((p/"build/receipt.json").read_bytes())):
            raise ValueError("工程在复测期间有变化，已丢弃旧结果。")
        save_json(dest,record)
    put()
    try:
        if (p/"io.json").exists():
            from .blackbox import evaluate
            from .acceptance import probes
            from .team_store import state_for, artifact
            job=state_for(p)
            extra={}
            if job and job["cards"].get("plan",{}).get("approved"):
                approved=artifact(p,job["cards"]["plan"])
                if approved.get("probe") and approved["spec"]==read_json(p/"io.json"):
                    extra["guard"]=probes(approved)
            proof=record["report"]=evaluate(p,extra)
            if not proof["ok"]:raise ValueError(proof["failures"][0]["reason"])
            msg=f"另有 {len(extra['guard'])} 组抗扰动对照。" if extra else "仅核对底层和状态范围。"
            summary=f"I/O 自动守卫 · {len(proof['groups']['auto'])} 组额外压力刺激，{proof['ticks']} 帧，重复复位轨迹一致。"+msg+"仍需核对功能用例。"
        else:
            summary=invoke([PYTHON,"-X","utf8","-m","lab.challenge",p],BASE,timeout=180,stdout_only=True)
        record.update(status="pass",summary="独立复测通过　"+summary+" 未连接实物。")
    except Exception as exc:
        from .assistant import local_diagnostic
        record.update(status="failed",summary=local_diagnostic(str(exc),p)[:670])
        put()
        raise
    put()
    return record


if __name__=="__main__":
    print(explore(Path(sys.argv[1]).resolve()))
