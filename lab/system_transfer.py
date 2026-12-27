"""Rebuild project groups from declared inputs. Never trust another computer's results."""
from __future__ import annotations

import json
import re
import tempfile
import uuid
from pathlib import Path
from .fsops import move_new

from . import systems
from .config import ensure_home
from .exchange import MAX,restore
from .hardware import digest,stamp
from .pipeline import allocate
from .workspace import save_json

INDEX="系统清单.json"
FORMAT="benchlab.system/1"
SUMMARY="系统与联调.md"
TRACE="联动仿真.csv"


def blueprint(record,trace=None):
    fields=("id","role","variant")
    data=dict(format=FORMAT,name=record["name"],integration=record["integration"],
              members=[{k:m[k] for k in fields} for m in record["members"]])
    if trace:data["connection"]={k:trace[k] for k in ("source","sink")}
    return data


def read_item(folder,name,limit,expected=None):
    path=folder/name
    if not path.is_file() or path.resolve()!=path or path.is_symlink():
        raise ValueError("请保留原始整组文件，找不到独立文件 "+name)
    if not 0<path.stat().st_size<=limit:
        raise ValueError(name+" 的大小不在预期范围。")
    with path.open("rb") as f:
        data=f.read(limit+1)
    if not 0<len(data)<=limit or (expected is not None and digest(data)!=expected):
        raise ValueError(name+" 摘要不符，请重新获取整组交接目录。")
    return data


def plan_import(home,file):
    """Validate a small manifest before opening any project files. No paths from JSON."""
    file=Path(file).absolute()
    if file.name!=INDEX:raise ValueError("请选择导出目录中的 "+INDEX+"。旧版本请先重新导出整组。")
    folder=file.parent
    hashes=json.loads(read_item(folder,"SHA256.json",16384))
    if (not isinstance(hashes,dict) or INDEX not in hashes or len(hashes)>53 or
            not all(isinstance(v,str) and re.fullmatch("[a-f0-9]{64}",v) for v in hashes.values())):
        raise ValueError("系统摘要格式有误。请重新导出整组。")
    spec=json.loads(read_item(folder,INDEX,131072,hashes[INDEX]))
    if (not isinstance(spec,dict) or spec.get("format")!=FORMAT or
            not {"name","integration","members"}<=spec.keys() or
            set(spec)-{"name","integration","members","format","connection"}):
        raise ValueError("无法识别该系统清单。请检查版本。")
    members=spec["members"]
    if not isinstance(members,list) or not all(isinstance(m,dict) and set(m)=={"id","role","variant"} for m in members):
        raise ValueError("系统成员格式不正确。")
    systems.validate(home,dict(spec,id=uuid.uuid4().hex))
    ids={m["id"] for m in members}
    expected={SUMMARY,INDEX}|{key+".zip" for key in ids}
    if "connection" in spec:
        c=spec["connection"]
        if not isinstance(c,dict) or set(c)!={"source","sink"} or not all(isinstance(s,str) for s in c.values()):
            raise ValueError("联动端口说明不完整。")
        match=re.fullmatch(r"([0-9]{3,8})\.(OUT|P[AB](?:[0-9]|1[0-5]))",c["source"])
        if not match or match[1] not in ids or c["sink"] not in ids or c["sink"]==match[1]:
            raise ValueError("联动端口必须属于组内两个不同项目。")
        expected.add(TRACE)
    if set(hashes)!=expected:raise ValueError("系统文件清单与项目列表不一致。")
    read_item(folder,SUMMARY,1024**2,hashes[SUMMARY])
    if TRACE in expected:read_item(folder,TRACE,MAX,hashes[TRACE])
    return folder,spec,hashes


def import_group(home,file,progress=lambda msg:None):
    """Stage and validate each source bundle before installing any new project."""
    home=ensure_home(Path(home).resolve())
    source,spec,hashes=plan_import(home,file)
    if any((home/d).resolve()!=home/d for d in ("systems","projects")):
        raise ValueError("个人工程和系统目录不能是链接。")
    with tempfile.TemporaryDirectory(dir=home,prefix="group-") as scratch:
        stage=Path(scratch)
        buffer=stage/"member.zip"
        parts=[]
        for i,m in enumerate(spec["members"],1):
            key=m["id"]
            progress(f"检查子工程 {key}   ·   {i} / {len(spec['members'])}")
            name=key+".zip"
            buffer.write_bytes(read_item(source,name,MAX-1,hashes[name]))
            parts.append((m,restore(buffer,stage)))
        first=int(allocate(home).name)
        remap={m["id"]:f"{first+i:03d}" for i,(m,_) in enumerate(parts)}
        record=dict(id=uuid.uuid4().hex,name=spec["name"],integration=spec["integration"],
                    members=[dict(m,id=remap[m["id"]]) for m,_ in parts],
                    updated=stamp(),imported_ids=remap)
        if "connection" in spec:
            link=spec["connection"]
            key,pin=link["source"].split(".")
            record["suggested"]=dict(source=remap[key]+"."+pin,sink=remap[link["sink"]])
        systems.validate(home,record)
        path=home/"systems"/(record["id"]+".json")
        path.parent.mkdir(parents=True,exist_ok=True)
        moved=[]
        try:
            for member,old in parts:
                dest=systems.reference(home,remap[member["id"]])
                if dest.exists():raise ValueError("新编号已占用，请刷新项目列表，重新导入。")
                move_new(old,dest)
                moved.append((old,dest))
            if path.exists():raise ValueError("系统编号已占用，请重新导入。")
            save_json(path,record)
        except Exception:
            # Only undo directories this call just installed. Never touch older projects.
            for old,dest in reversed(moved):
                move_new(dest,old)
            raise
    return record
