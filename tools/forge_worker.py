"""Private IPC. Only a local verified build is passed by BenchLab; binary requests are not accepted."""
import json
import sys
from pathlib import Path


def worker(request):
    from lab.forge_model import program
    from lab.forge_firmware import config
    script=request["script"]
    if "out" not in request:
        lua,rows,_=program(script,request["period"])
        return [{"name":name,"duration":d,"step":s,"start":t} for name,d,s,_,t in rows]
    from lab.forge_elf import load
    from lab.forge_cpu import run_cases
    config(request)
    return run_cases(load(request["out"],request["meta"]),request,script)


if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    try:
        answer={"ok":True,"result":worker(json.loads(sys.stdin.buffer.read((1<<20)+1)))}
    except Exception as exc:
        from lab.forge_cpu import explanation
        msg=explanation(exc)
        if isinstance(exc,ImportError):
            msg="请在工作台目录运行 install.cmd full 后复测。"+msg
        answer={"ok":False,"reason":type(exc).__name__+" · "+msg[:950]}
    print(json.dumps(answer, ensure_ascii=True, allow_nan=False))
