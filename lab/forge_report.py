"""Offline inspection of measured target-binary bus transactions, not a live device UI."""
from __future__ import annotations

from base64 import b64encode
import json
from pathlib import Path
from . import forge_store as db
from .config import BASE


def render(folder:Path, *, replay=False) -> str:
    db.require(folder)
    target=db.body(folder,"build/result")
    spec=db.body(folder,"route")
    suites=[]
    for key,label in (("qa","功能"),("stress","压力")):
        stats=db.body(folder,"build/"+key)
        if replay and any(not item.get("activity") for item in stats["cases"]):
            # A previous local run may predate the extended sampler. Refresh
            # only from the sealed local image, never an incoming binary.
            from .forge_trial import trial
            from .forge_exchange import _log_identity, MODELS
            script=db.bounded(folder,MODELS[key]).decode("utf8")
            fresh=trial(folder/"build",target,spec,script)
            if not fresh["passed"] or _log_identity(fresh)!=_log_identity(stats):
                raise ValueError("新旧回放不一致，请先从源码进行独立复测。")
            stats=fresh
        for case in stats["cases"]:
            suites.append(dict(case,suite=label))
    data=dict(title=spec["title"],board=spec["official_name"],platform=spec["fqbn"],
              version=spec["version"],image=target["image_sha256"],bytes=target["flash_used"],
              ram=target["ram"],used=target["static_ram"],cases=suites)
    return html(data)


def html(data):
    """Package a measured data set for the offline viewer, without any active HTML input."""
    content=b64encode(json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).decode()
    template=(BASE/"assets"/"forge-trace.html").read_text(encoding="utf8")
    if template.count("@@DATA@@")!=1:
        raise ValueError("内置回放视图不完整，请修复安装。")
    return template.replace("@@DATA@@",content)
