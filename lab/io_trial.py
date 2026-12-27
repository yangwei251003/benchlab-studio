"""Transient what-if inputs. Never mutate source, test definitions or an evidence receipt."""
from __future__ import annotations
import json
from pathlib import Path
import subprocess
import sys

from .config import BASE, PYTHON
from .evidence import check
from .hardware import FLAGS, digest
from .io_fixture import simulate, symbols, bits, validate_events
from .io_plan import confirm_io, _integer
from .workspace import read_json


def case_for(d,rows,offline,events=None):
    if type(offline)!=bool or (offline and not d["oled"]):raise ValueError("没有可模拟的 OLED。")
    if not isinstance(rows,list) or not 1<=len(rows)<=400:raise ValueError("临时试验需要 1–400 步。")
    steps=[];total=0
    for i,row in enumerate(rows,1):
        if not isinstance(row,list) or len(row)!=(3 if d.get("hx711") or d.get("pot") else 2):
            if d.get("pot"):raise ValueError("每步需要持续时间、激活 ID 和旋钮原码。")
            raise ValueError("请核对每行输入，采集工程需要第三项原码或 null。")
        dt,active=row[:2]
        if d.get("pot"):
            from .targets import profile
            _integer(row[2],0,profile(d).adc_max,"旋钮原码")
        elif len(row)==3 and row[2] is not None:_integer(row[2],-8388608,8388607,"原码")
        if _integer(dt,10,60000,f"步骤 {i} 时长")%10:raise ValueError(f"步骤 {i} 使用 10 ms 的整数倍。")
        bits(d["inputs"],active)
        total+=dt
        steps.append([dt,active,{},*row[2:]])
    if total>90000:raise ValueError("一次试验最多 90 秒，请缩短输入序列。")
    if events is None:events={}
    if not isinstance(events,dict) or events.keys()-{"outages","skips"}:raise ValueError("仅支持断屏时段和丢拍注入。")
    case=dict(name="临时试验",steps=steps,offline=offline,**events)
    validate_events(d,case,total)
    return case


def trial(folder,rows,offline=False,events=None):
    folder=Path(folder).resolve()
    ok,why=check(folder)
    if not ok:raise ValueError("需使用已验证的固件。"+why)
    d=confirm_io(folder).spec
    case=case_for(d,rows,offline,events)
    image=(folder/"build/app.bin").read_bytes()
    if digest(image)!=read_json(folder/"build/result.json")["sha256"]:
        raise ValueError("固件版本发生变化，请重跑软件验证。")
    stamp=read_json(folder/"build/receipt.json")
    result=simulate(image,d,case,symbols(folder))
    if not check(folder)[0] or read_json(folder/"build/receipt.json")!=stamp:
        raise ValueError("运行中工程发生变化。本次结果已丢弃，请重新验证。")
    result.update(trial=True,offline=offline,image=digest(image))
    return result


def run_trial(folder,rows,offline=False,events=None):
    """Use a bounded child process for the emulator, independent of the UI."""
    proc=subprocess.run([str(PYTHON),"-X","utf8","-m","lab.io_trial",str(Path(folder).resolve())],
                        input=json.dumps([rows,offline,events],ensure_ascii=True).encode("ascii"),
                        capture_output=True,cwd=BASE,creationflags=FLAGS,timeout=45)
    if proc.returncode:raise ValueError(proc.stderr.decode("utf8","replace")[-800:] or "试验中断。请检查仿真环境。")
    return json.loads(proc.stdout)


if __name__=="__main__":
    try:
        rows,offline,events=json.loads(sys.stdin.buffer.read(128000))
        print(json.dumps(trial(sys.argv[1],rows,offline,events),separators=(",",":")))
    except Exception as error:
        print(str(error),file=sys.stderr)
        raise SystemExit(1)
