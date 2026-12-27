"""Repeatable, implementation-blind stimuli and diagnostics for the selected software bench.

No source parsing, custom commands, probes or model calls. Execute only the app.bin
whose ELF, sources and build receipt agree. Keep automatic guard checks separate
from a user's or a test author's behavioural assertions.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import json
import random
import subprocess
import sys
import time

from .config import BASE, PYTHON
from .hardware import FLAGS, current_build, digest
from .io_fixture import FIELDS, bits, expect, labels, simulate, symbols, validate
from .io_plan import confirm_io
from .workspace import read_json


def pack(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"))


def probes(d):
    """Absolute times and stimulus values are generated solely from the I/O interface."""
    rng=random.Random(int(digest(pack(d).encode())[:12],16))
    inputs=d["inputs"]
    full=(1<<len(inputs))-1
    settle=max((p["ms"] for p in inputs),default=10)
    from .targets import profile
    maximum=profile(d).adc_max if d.get("pot") else 0
    bridge=bool(d.get("hx711"))

    def step(ms,mask=0,sample=0):
        row=[ms,labels(inputs,mask),{}]
        if bridge or maximum:row.append(sample)
        return row

    def case(name,steps,offline=False):
        return dict(name=name,steps=steps,offline=offline)

    # Cover every filter's exact switching threshold and rapid alternation.
    rows=[step(600)]
    for i,a in enumerate(inputs):
        for duration in sorted({10,max(10,a["ms"]-10),a["ms"],a["ms"]+10}):
            rows.extend([step(duration,1<<i),step(a["ms"])])
    if maximum:
        mid=(maximum+1)//2
        yield case("旋钮端点与中点邻码",[step(400,0,s) for s in (0,1,mid-1,mid,mid+1,maximum-1,maximum,0)])
        ramp=[(i*maximum)//100 for i in range(101)]
        yield case("正反行程与满量程阶跃",[step(30,0,s) for s in ramp+ramp[::-1]]+
                   [step(10,full,s) for s in [maximum,0]*12]+[step(900)])
    if inputs:
        yield case("跨滤波边界",rows)
        yield case("冷启动全有效与持续占用",[step(2400,full),step(700),step(2700,full),step(1200)])
    seq=list(range(len(inputs)))
    rows=[step(700)]
    for order in (seq,seq[::-1]):
        mask=0
        for i in order:
            mask|=1<<i
            rows.append(step(settle+10,mask))
        for i in order:
            mask&=~(1<<i)
            rows.append(step(settle,mask))
    if inputs:yield case("并发动作与逆序释放",rows)
    yield case("组合抖动与长空窗",[step(rng.choice([10,20,30,40,100,150]),rng.randrange(full+1),
                  rng.randrange(-8388608,8388608) if bridge else rng.randrange(maximum+1) if maximum else 0) for _ in range(90)]+[step(2200)])
    if not profile(d).legacy:
        yield dict(case("暂停采样与计时器回绕",[step(300),step(470,full,maximum),step(1330),step(360,full)]),
                   skips=[[90,20],[260,510],[490,4294966000],[2100,80]])
    if d["oled"]:
        yield case("启动无应答与重试",[step(1200),step(1350,full),step(1800)],True)
        yield dict(case("运行中断屏与重新初始化",[step(1000),step(1040,full),step(1860)]),
                   outages=[[1000,2040]])
    if bridge:
        values=[None,-8388608,-1,0,1,8388607,None,0,0,-4194304,4194303,None]
        yield case("双极饱和与转换中断",[step(600)]+[step(1100 if s is None else 500,0,s) for s in values])
        yield case("重复新样本与丢样",[step(600,full,None),step(1500,0,12345),step(2000,0,None),
                                    step(1300,full,12345),step(1100,0,-12345)])


def mismatches(d,r,case,limit=5):
    """Explain deviations using an observation-only second pass. Never counts as a pass."""
    result=[]
    for i,(start,ms,active,*_) in enumerate(r["steps"],1):
        want=case["steps"][i-1][2]
        end=(start+ms)//10-1
        for fieldset,first in [(want.get("always",{}),start//10),(want,end)]:
            for key,value in fieldset.items():
                if key=="always":continue
                for k in range(first,end+1):
                    frame=r["frames"][k]
                    try:expect(d,frame,{key:value})
                    except ValueError:
                        actual=frame[FIELDS.index(key)]
                        if key=="leds":actual=labels(d["leds"],actual)
                        result.append(dict(step=i,ms=k*10,key=key,all=fieldset is not want,
                                           expected=value,got=actual,inputs=active,filtered=labels(d["inputs"],frame[2]),
                                           state=frame[3],value=frame[4]))
                        if len(result)>=limit:return result
                        break
    return result


def inspect(folder, suites, automatic=True, progress=None):
    """Run in a child process, with lengths checked *before* constructing a timeline."""
    folder=Path(folder).resolve()
    d=confirm_io(folder,complete=False).spec
    if not current_build(folder):raise ValueError("当前固件与源码或编译记录不一致。")
    image=(folder/"build/app.bin").read_bytes()
    surface=symbols(folder)
    if not isinstance(suites,dict) or set(suites)-{"qa","stress","original","guard"}:raise ValueError("未知测试批次。")
    for v in suites.values():validate(d,v,full=False)
    names=[c["name"] for rows in suites.values() for c in rows]
    if len(set(names))!=len(names):raise ValueError("不同测试批次中有重名的场景。")
    report=dict(version=1,sha256=digest(image),groups={},failures=[],ticks=0,assertions=0,samples=0,
                states=[],declared=sorted(map(int,d.get("states",{}))),lit=[],stimulus=digest(pack(d).encode())[:12])
    from .targets import profile
    b=profile(d)
    report.update(target=b.key,processor=b.cpu,boundary=b.boundary)
    groups=list(suites.items())
    if automatic:groups.append(("auto",list(probes(d))))
    states=set()
    on=0
    for group,rows in groups:
        for index,case in enumerate(rows,1):
            if progress:progress(group,index,len(rows))
            proof=dict(name=case["name"],index=index,status="failed")
            report["groups"].setdefault(group,[]).append(proof)
            try:
                r=simulate(image,d,case,surface)
                frames=r["frames"]
                undeclared={f[3] for f in frames}-set(report["declared"])
                if group!="original" and report["declared"] and undeclared:
                    raise ValueError("出现未声明状态 "+str(sorted(undeclared)))
                if group=="auto" and index==1:
                    # A second cold boot must reproduce the observable trace.
                    other=simulate(image,d,case,surface)
                    if r!=other:raise ValueError("相同输入从复位回放两次结果不同。")
                    report["repeat"]=digest(pack(other["frames"]).encode())[:16]
                if group=="auto" and case.get("outages") and not r["display"]["recoveries"]:
                    raise ValueError("未观察到断屏后的完整重新初始化和亮屏。")
                counts=Counter(f[3] for f in frames)
                states.update(counts)
                for f in frames:on|=f[6]
                proof.update(status="pass",ticks=len(frames),checks=r["checks"],states=sorted(counts),
                             samples=len(r.get("samples",[])),nacks=r["display"]["nacks"],
                             scans=r["display"]["scans"],recoveries=r["display"]["recoveries"],
                             trace=digest(pack(frames).encode())[:16])
                report["ticks"]+=len(frames)
                report["assertions"]+=r["checks"]
                report["samples"]+=proof["samples"]
            except ValueError as exc:
                bad=dict(group=group,index=index,name=case["name"],reason=str(exc)[:550])
                if group!="auto" and len(report["failures"])<6 and "期望" in str(exc):
                    observe=dict(case,steps=[[ms,a,{},*extra] for ms,a,_,*extra in case["steps"]])
                    try:bad["detail"]=mismatches(d,simulate(image,d,observe,surface),case)
                    except ValueError:pass
                report["failures"].append(bad)
                if len(report["failures"])>=12:break
        if len(report["failures"])>=12:break
    if not current_build(folder) or digest(image)!=read_json(folder/"build/result.json")["sha256"]:
        raise ValueError("运行期间固件改变，请重新验证。")
    report["states"]=sorted(states)
    report["lit"]=labels(d["leds"],on).split()
    report["ok"]=not report["failures"]
    return report


def evaluate(folder,suites,automatic=True,*,cancel=None,progress=None,timeout=240):
    """Keep native emulation faults, timeouts and cancellation out of Qt and Codex."""
    import tempfile
    import os
    from contextlib import suppress
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage=Path(tmp)
        request=stage/"request.json"
        request.write_text(pack(dict(suites=suites,automatic=automatic)),encoding="utf8")
        cmd=[str(PYTHON),"-X","utf8","-m","lab.blackbox",str(Path(folder).resolve()),str(stage.resolve())]
        with (stage/"errors.txt").open("wb") as err:
            proc=subprocess.Popen(cmd,cwd=BASE,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=err,
                                  creationflags=FLAGS)
            try:
                end=time.monotonic()+timeout
                seen=None
                while proc.poll() is None:
                    if cancel and cancel.is_set():raise InterruptedError("台架已停止。")
                    if time.monotonic()>=end:raise TimeoutError("软件台架运行超时，请缩短压力场景或检查固件是否阻塞。")
                    if progress:
                        with suppress(OSError,ValueError):
                            status=read_json(stage/"progress.json")
                            if status and status!=seen:
                                seen=status
                                progress(*status)
                    try:proc.wait(timeout=.24)
                    except subprocess.TimeoutExpired:pass
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=6)
        if proc.returncode:
            raise ValueError((stage/"errors.txt").read_text(encoding="utf8",errors="replace")[-900:] or
                             "仿真进程意外退出。检查依赖后继续，未计为通过。")
        data=read_json(stage/"report.json")
        if not isinstance(data,dict) or not current_build(folder) or data["sha256"]!=read_json(folder/"build/result.json")["sha256"]:
            raise ValueError("压力测试结果未通过版本核对。")
        return data


if __name__=="__main__":
    try:
        from .workspace import save_json
        root=Path(sys.argv[1]).resolve()
        work=Path(sys.argv[2]).resolve()
        if work.parent!=root:raise ValueError("测试目录错误。")
        save_json(work/"report.json",inspect(root,**read_json(work/"request.json"),
                  progress=lambda *v:save_json(work/"progress.json",list(v))))
    except Exception as e:
        print(e,file=sys.stderr)
        raise SystemExit(1)
