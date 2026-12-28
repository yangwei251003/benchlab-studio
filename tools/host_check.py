"""Optional local Codex host discovery in a disposable profile, without a model turn."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from lab.assistant import Codex,codex_exe,FLAGS


def test_host(exe,root):
    home=root/"profile"
    work=root/"workspace"
    home.mkdir()
    skill=work/".agents"/"skills"/"benchlab"
    skill.mkdir(parents=True)
    shutil.copyfile(BASE/"integrations/benchlab/SKILL.md",skill/"SKILL.md")
    cmd=Path(sys.executable).resolve().as_posix()
    script=(BASE/"integrations/bench_mcp.py").as_posix()
    args=["-I","-B","-X","utf8",script]
    config=("[features]\nplugins = false\nremote_plugin = false\n[mcp_servers.benchlab]\ncommand = "+json.dumps(cmd,ensure_ascii=False)+
            "\nargs = "+json.dumps(args,ensure_ascii=False)+"\nstartup_timeout_sec = 30\n")
    (home/"config.toml").write_text(config,encoding="utf8")
    keys={"systemroot","comspec","path","temp","tmp","pathext","windir","programfiles","programfiles(x86)",
          "commonprogramfiles","programdata","processor_architecture","number_of_processors","systemdrive"}
    env={key:value for key,value in os.environ.items() if key.lower() in keys}
    for name in ("APPDATA","LOCALAPPDATA","USERPROFILE","HOME"):
        env[name]=str(root/"user")
    (root/"user").mkdir()
    env["CODEX_HOME"]=str(home)
    env["BENCHLAB_HOME"]=str(root/"lab")
    env["PYTHONUTF8"]="1"
    bot=Codex()
    bot.proc=subprocess.Popen([exe,"app-server"],cwd=work,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,creationflags=FLAGS)
    def listen():
        try:
            for line in bot.proc.stdout:
                try:bot.events.put(json.loads(line))
                except ValueError:pass
        finally:bot.events.put(None)
    threading.Thread(target=listen,daemon=True).start()
    try:
        bot._rpc("initialize",dict(clientInfo=dict(name="benchlabcheck",title="BenchLab check",version="3.4.0"),
                                   capabilities=dict(experimentalApi=True)))
        bot._send(dict(method="initialized",params={}))
        data=bot._rpc("skills/list",dict(cwds=[str(work)],forceReload=True))["data"]
        entries=[s for d in data for s in d["skills"] if s.get("name")=="benchlab"]
        assert len(entries)==1 and entries[0]["enabled"] and Path(entries[0]["path"]).resolve()==skill/"SKILL.md", "project skill not loaded"
        print("PASS project Skill benchlab / skills/list",flush=True)
        reply=bot._rpc("mcpServerStatus/list",dict(serverName="benchlab",detail="full"),timeout=50)
        servers=[v for v in reply["data"] if v.get("name")=="benchlab"]
        assert len(servers)==1,"stdio server not loaded"
        tools=set(servers[0]["tools"])
        assert tools=={"calculate","compare","catalog","inspect_circuit","boards","inspect_io"}, (servers[0].get("runtimeStatus"),len(tools))
        print("PASS Codex app-server / mcpServerStatus/list /",len(tools),"tools",flush=True)
    finally:
        bot.close()
        bot.proc.wait(timeout=15)


if __name__=="__main__":
    (BASE/".check").mkdir(exist_ok=True)
    cleanup=tempfile.TemporaryDirectory(dir=BASE/".check",prefix="host ")
    try:
        test_host(codex_exe(),Path(cleanup.name))
    finally:
        # Windows may keep a child file handle open briefly while App Server exits.
        deadline=time.monotonic()+15
        while True:
            try:
                cleanup.cleanup()
                break
            except PermissionError:
                if time.monotonic()>=deadline:raise
                time.sleep(.25)
    print("PASS temporary configuration only / no account or model request")
