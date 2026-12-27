"""Verify the executable snippets in the open I/O handbook in a fresh user profile."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    text=(ROOT/"docs/OPEN_IO.md").read_text(encoding="utf8")
    io,scenarios=re.findall(r"```json\n(.*?)```",text,re.S)
    logic,=re.findall(r"```c\n(.*?)```",text,re.S)
    with tempfile.TemporaryDirectory(prefix="BenchLab sample ") as scratch:
        home=Path(scratch).resolve()
        def call(*args):
            proc=subprocess.run([sys.executable,"-X","utf8","bench.py",*args],cwd=ROOT,
                                env=dict(os.environ,BENCHLAB_HOME=str(home)),capture_output=True,timeout=175)
            if proc.returncode:
                raise ValueError(proc.stderr.decode("utf8","replace")[-500:])
            return json.loads(proc.stdout)
        path=home/"io-demo.json"
        path.write_text(io,encoding="utf8")
        key=call("new","--target","f103","--title","触发实验","--goal","常开键滤波后点亮指示灯",
                 "--equipment","从零开始","--budget","100","--level","入门")["id"]
        project=home/"projects"/key
        args=["io-plan",key,str(path)]
        assert not call(*args)["written"] and not (project/"io.json").exists()
        assert call(*args,"--apply")["written"]
        (project/"firmware/logic.c").write_text(logic,encoding="utf8")
        (project/"scenarios.json").write_text(scenarios,encoding="utf8")
        check=call("verify",key)
        assert check["status"]=="verified" and not check["physical"]
        assert call("status",key)["verified"]==5
        page=Path(call("report",key)["file"]).read_text(encoding="utf8")
        assert "滤除短脉冲" in page and "<!--PAYLOAD-->" not in page
        exported=call("export",key)["file"]
        with zipfile.ZipFile(exported) as z:
            assert z.testzip() is None and "io.json" in z.namelist()
        received=call("import",exported)
        assert not received["verified"] and received["id"]!=key
        assert not call("status",received["id"])["valid"]
        assert call("verify",received["id"])["summary"]==check["summary"]
        print("PASS handbook / CLI from blank F103 to HTML and verified re-import",check["summary"])


if __name__=="__main__":
    main()
