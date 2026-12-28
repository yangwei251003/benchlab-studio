"""Local project journal. The observation room gets copies, never the execution objects."""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
from copy import deepcopy
import json
import os
import re
import threading
import time

from .hardware import digest, stamp
from .workspace import read_json, save_json
from .team_link import clean

ROLES={"lead":"主理人","code":"固件工程师","qa":"独立测试","stress":"压力测试","docs":"交付编辑","rig":"自动台架"}
NAMES={"lead":"阿澈","code":"焊仔","qa":"米粒","stress":"小飙","docs":"柚子","rig":"探针"}
SECTIONS={"plan":"设计与接线","code":"应用程序","qa":"功能用例","stress":"压力用例","docs":"操作指南",
          "rig":"台架记录","final":"验收报告"}
WORKERS=("code","qa","stress","docs")
TEAM=".bench-team"
PROTECTED=("project.json","decision.json","io.json","board.json","assembly.json","prices.json","bom.csv","checks.json",
           "装配与验收.md","scenarios.json","方案设计.md","使用说明.md","测试报告.md","需求与验证.md")
ACTIVE=("working","checking","repairing","connecting")
END=("completed","paused","blocked")
def now():
    return time.time_ns()//1_000_000


def strict(path):
    path=Path(path).absolute()
    if path!=path.resolve() or path.is_symlink():raise ValueError("请用本地真实目录，不能经由链接读写协作任务。")
    return path


def sources(folder):
    folder=strict(folder)
    if (folder/"forge.json").is_file():
        from .forge_store import inputs
        return inputs(folder)
    rows=list(PROTECTED)
    firmware=strict(folder/"firmware")
    if firmware.is_dir():
        rows+=[f.relative_to(folder).as_posix() for f in sorted(firmware.iterdir()) if f.suffix.lower() in (".c",".h")]
    return {name:digest(strict(folder/name).read_bytes()) for name in rows if (folder/name).is_file()}


@contextmanager
def exclusive(folder):
    """Per-project process lease, released by the OS on an unclean exit."""
    lock=strict(folder/TEAM/"lease")
    lock.parent.mkdir(exist_ok=True)
    with lock.open("a+b") as handle:
        try:
            handle.seek(0)
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:raise RuntimeError("这个工程已由另一个工作台运行。请在原窗口查看。") from exc
        yield


def running_elsewhere(folder):
    """Probe the existing OS lease without starting a worker or creating a file."""
    path=strict(folder/TEAM/"lease")
    if not path.is_file():
        return False
    try:
        with path.open("r+b") as handle:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
                handle.seek(0)
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def state_for(folder):
    f=strict(folder/TEAM/"journal.json")
    x=read_json(f,{})
    if not x:return {}
    if (not isinstance(x,dict) or x.get("version")!=1 or not isinstance(x.get("events"),list)
        or not isinstance(x.get("cards"),dict) or not isinstance(x.get("roles"),dict)):
        raise ValueError("协作记录格式不匹配，工程文件已保留。可从工程新建复审副本。")
    return x


def artifact(folder,card,*,approved=True):
    if not card or (approved and not card.get("approved")):raise ValueError("这项成果尚未放行。")
    name=card["file"]
    if not re.fullmatch(r"[a-z]+-[0-9_]+\.json",name):raise ValueError("协作记录名称错误。")
    p=strict(folder/TEAM/"submissions"/name)
    raw=p.read_bytes()
    if digest(raw)!=card["sha"]:raise ValueError("成果内容已改变，不能继续使用原审核记录。")
    return json.loads(raw.decode("utf8"))


def snapshot_status(folder,data):
    """Return warning and a distinct revalidated flag. Never refresh prior sign-offs."""
    from . import evidence
    if data.get("status")!="completed":return "",False
    if data.get("kind")=="forge":
        from .forge_store import verified
        ok,message=verified(folder)
        return ("" if ok else message),False
    try:
        previous=data["inputs"]
        inputs=sources(folder)
        changed={k for k in previous.keys()|inputs.keys() if inputs.get(k)!=previous.get(k)}
        if changed:
            # A driver refresh can pass local verification without inheriting sign-off
            # from another binary. The former seven cards stay historical.
            if previous.keys()!=inputs.keys() or not changed<= {"firmware/main.c","firmware/io.h","装配与验收.md"}:
                return "工程在审签后有改动。请从当前工程另建复审副本。",False
            from .io_plan import confirm_io
            try:confirm_io(folder)
            except ValueError:return "驱动或装配说明有改动，与本版生成结果不一致。请在副本上复审。",False
        cards=data["cards"]
        for key in SECTIONS:artifact(folder,cards[key])
        final=artifact(folder,cards["final"])
        original=final["sha256"]
        current_image=read_json(folder/"build/result.json",{}).get("sha256")
        if ((not changed and current_image!=original) or artifact(folder,cards["rig"])["sha256"]!=original):
            return "固件与审签版本不同。请从当前工程新建独立复审副本。",False
        valid,reason=evidence.check(folder)
        if not valid:return reason,False
        if not changed and evidence.revision(folder)==final["revision"]:return "",False
        from . import challenge
        receipt=challenge.current(folder)
        proof=receipt.get("report",{})
        if (receipt.get("status")=="pass" and proof.get("ok") is True and not proof.get("failures")
                and current_image and proof.get("sha256")==current_image
                and proof.get("repeat") and proof.get("groups",{}).get("auto")):
            if changed:
                note="固件已变化" if current_image!=original else "固件一致"
                return ("本版驱动或装配说明已更新，"+note+"。本版软件验证与独立复测已通过，"
                        "原审签只适用于旧版。重新审签请建独立复审副本。"),False
            return "",True
        return "软件验收通过，验证环境与审签时不同。请运行独立复测。",False
    except (KeyError,OSError,ValueError,TypeError,AttributeError):
        return "审签记录不完整或校验失败，请检查工程文件并重新复审。",False


def snapshot_warning(folder,data):
    return snapshot_status(folder,data)[0]


def efficiency(events):
    """Observed overlap in completed model turns, excluding model startup and offline tests."""
    spans=[]
    for e in events:
        if e.get("kind")=="turn" and e.get("duration",0)>0:
            spans.extend([(e["ms"]-e["duration"],1),(e["ms"],-1)])
    active=work=busy=overlap=last=peak=0
    for ms,delta in sorted(spans):
        if active:busy+=ms-last
        if active>=2:overlap+=ms-last
        work+=active*(ms-last)
        active+=delta
        peak=max(peak,active)
        last=ms
    return dict(peak=peak,work=work,busy=busy,overlap=overlap)


class Journal:
    def __init__(self,folder,model,resume=False):
        self.folder=strict(folder)
        self.root=strict(folder/TEAM)
        self.root.mkdir(exist_ok=True)
        self.index=strict(self.root/"journal.json")
        self.lock=threading.RLock()
        self.last_start=time.monotonic()
        self.stop_at=None
        self.counter=0
        self.data=state_for(folder)
        if not self.data:
            self.data=dict(version=1,status="starting",started=now(),elapsed=0,attempt=0,roles={},cards={},
                           events=[],changes=[],title=read_json(folder/"project.json")["name"],inputs=sources(folder))
        elif not resume:raise ValueError("该工程已有团队记录。请使用继续或另建复审副本。")
        elif self.data["status"]=="completed":raise ValueError("本轮已完成。请使用独立副本复审。")
        self.offset=self.data["elapsed"]
        self.counter=len(self.data["events"])
        self.data.update(status="running",attempt=self.data["attempt"]+1,model=model,reason="",roles={})

    def elapsed(self):
        return self.offset+int(((self.stop_at or time.monotonic())-self.last_start)*1000)

    def snapshot(self):
        with self.lock:
            out=deepcopy(self.data)
            out["elapsed"]=self.elapsed()
            return out

    def fence(self):
        actual=sources(self.folder)
        if self.data["inputs"]!=actual:
            names=sorted(k for k in self.data["inputs"].keys()|actual.keys() if self.data["inputs"].get(k)!=actual.get(k))
            raise ValueError("检测到会话外改动，已保护现有文件。请从当前工程另建独立副本。变化项 "+"、".join(names[:4]))
        for key,c in self.data["cards"].items():
            if key not in SECTIONS:raise ValueError("存在未知成果。")
            artifact(self.folder,c,approved=False)

    def event(self,role,phase,note,*,kind="update",to=None,section=None,**extra):
        if role not in ROLES or (to and to not in ROLES):raise ValueError("无效工位")
        with self.lock:
            self.counter+=1
            ms=self.elapsed()
            entry=dict(id=self.counter,ms=ms,at=now(),role=role,phase=phase,
                       note=clean(note,self.folder)[:420],kind=kind,to=to,section=section,**extra)
            self.data["events"].append(entry)
            if kind!="turn":self.data["roles"][role]=entry
            self.data.update(elapsed=ms,updated=entry["at"])
            save_json(self.index,self.data)
            return entry

    def stage(self,role,key,payload,short):
        if key not in SECTIONS:raise ValueError("未知交付类型。")
        path=strict(self.root/"submissions"/(key+"-"+stamp()+".json"))
        save_json(path,payload)
        with self.lock:
            old=self.data["cards"].get(key,{})
            card=dict(file=path.name,sha=digest(path.read_bytes()),approved=False,
                      rev=old.get("rev",0)+1,short=clean(short,self.folder)[:180])
            if old:self.data["changes"].append(dict(section=key,at=self.elapsed(),card=old))
            self.data["cards"][key]=card
            self.event(role,"submitted",short,kind="submit",to="lead" if role!="lead" else "rig",section=key,
                       rev=card["rev"],sha=card["sha"])
            return card

    def approve(self,key,why,*,file_changes=False):
        with self.lock:
            card=self.data["cards"][key]
            artifact(self.folder,card,approved=False)
            if file_changes:self.data["inputs"]=sources(self.folder)
            card.update(approved=True,when=self.elapsed(),reason=clean(why,self.folder)[:300])
            self.data.setdefault("first",card["when"])
            self.event("lead","checking",SECTIONS[key]+" · "+why,kind="approve",section=key,
                       rev=card["rev"],sha=card["sha"])
            if key in WORKERS:self.event(key,"accepted","已放行 · "+card["short"],kind="accepted",section=key)

    def get(self,key,*,pending=False):
        return artifact(self.folder,self.data["cards"].get(key),approved=not pending)

    def finish(self,status,message):
        with self.lock:
            self.stop_at=time.monotonic()
            self.data.update(status=status,reason=clean(message,self.folder)[:650],
                             timing=efficiency(self.data["events"]))
            for k,v in self.data["roles"].items():
                if v["phase"] in ACTIVE:self.data["roles"][k]=dict(v,phase="idle" if status=="completed" else "paused")
            self.event("lead",status,message,kind="finish")
