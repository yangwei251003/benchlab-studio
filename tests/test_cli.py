import json
import os
import subprocess
import sys

from lab.config import BASE
from lab.hardware import FLAGS


def call(tmp, *args, expected=0):
    res=subprocess.run([sys.executable,"-X","utf8",str(BASE/"bench.py"),*args],cwd=tmp,timeout=90,
         env={**os.environ,"BENCHLAB_HOME":str(tmp/"个人 资料")},capture_output=True,encoding="utf8",creationflags=FLAGS)
    assert res.returncode==expected,res.stderr
    return json.loads(res.stdout if expected in (0,3) else res.stderr)


def test_independent_cli_end_to_end(tmp_path):
    def cmd(*a,**kw):
        return call(tmp_path,*a,**kw)
    args=["--goal","带载分压板","--equipment","电源、万用表","--budget","80","--level","入门"]
    assert "270 Ω" in cmd("calc","3.3 V LED 压降 2 V，目标 5 mA")["value"]
    assert cmd("compare",*args)[0]["recipe"]=="loaded"
    assert not (tmp_path/"个人 资料").exists()
    assert cmd("validate",str(BASE/"examples/four-stage.json"))["pins"]["PB8"]=="OUT1"
    assert cmd("new","--title","分压","--recipe","loaded",*args)["id"]=="003"
    assert cmd("status","003")["valid"] is False
    assert cmd("verify","003")["physical"] is False
    assert cmd("status","003")["verified"]==5
    pack=cmd("export","003")
    assert cmd("import",pack["file"])["id"]=="004"
    assert not cmd("status","004")["valid"]
    assert cmd("verify","004")["status"]=="verified"
    assert len(cmd("projects"))==2
    assert cmd("new","--target","study","--title","新方向","--verify",*args,expected=3)["status"]=="partial"
    assert "error" in cmd("verify","../003",expected=1)
    assert "error" in cmd("calc","未描述题目",expected=1)
