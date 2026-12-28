"""Run all authored fixtures outside the desktop process with limits and no host API."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import time
import os

from .config import BASE, PYTHON, tools_home
from .assistant import FLAGS


def launch(payload, *, cancel=None, timeout=255):
    # Never put model text into a command, environment variable, or Python source.
    allowed={"SYSTEMROOT","WINDIR","TEMP","TMP","COMSPEC","SYSTEMDRIVE","NUMBER_OF_PROCESSORS"}
    env={k:v for k,v in os.environ.items() if k.upper() in allowed}
    env.update(BENCHLAB_HOME=str(BASE),BENCHLAB_TOOLS=str(BASE),USERPROFILE=str(BASE),HOME=str(BASE))
    if payload.get("meta",{}).get("fqbn","").startswith("arduino:avr:"):
        env["BENCHLAB_TOOLS"]=str(tools_home())
    arg=json.dumps(payload, ensure_ascii=True, allow_nan=False).encode("ascii")
    if len(arg)>1<<20:
        raise ValueError("台架输入过长。请拆分测试。")
    if cancel and cancel.is_set():
        raise InterruptedError("已取消台架。")
    end=time.monotonic()+timeout
    with subprocess.Popen([str(PYTHON),"-I","-X","utf8",str(BASE/"tools"/"forge_worker.py")],
                          cwd=BASE,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE,creationflags=FLAGS) as p:
        try:
            while True:
                if cancel and cancel.is_set():
                    raise InterruptedError("已取消台架。")
                if time.monotonic()>end:
                    raise TimeoutError("台架超时，已停止独立进程。检查死循环或拆分过长用例。")
                try:
                    data,err=p.communicate(arg,timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    arg=None
        except BaseException:
            if p.poll() is None:
                p.kill()
            p.communicate()
            raise
    if p.returncode or not data or len(data)>12<<20:
        raise ValueError("独立台架异常终止。请检查安装依赖、内存及场景规模。")
    reply=json.loads(data)
    if not reply.get("ok"):
        raise ValueError(reply.get("reason","台架错误"))
    return reply["result"]


def validate(script,period,*,cancel=None):
    return launch({"script":script,"period":period},timeout=18,cancel=cancel)


def trial(out:Path,meta,spec,script,*,cancel=None):
    return launch({"out":str(out.resolve()), "meta":meta, "script":script, "period":spec["period"],
                   "features":spec["features"]},cancel=cancel)
