"""Project-local receipts and versioned, content-addressed hardware records."""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile

from .config import ensure_home
from .workspace import save_json, read_json, _atomic_text
from .team_store import strict, artifact, state_for, SECTIONS
from .hardware import stamp
from .forge_sources import Sources
from .forge_contract import compact, text, ref_code, fingerprint as normalize_part
from .forge_firmware import ABI, SKETCH, check_source
from .fsops import move_new


def is_forge(folder):
    return bool(folder and (folder/"forge.json").is_file() and
                (read_json(folder/"project.json",{}) or {}).get("kind")=="forge")


def root(folder):
    return strict(folder.parent.parent)


def home_cache(home):
    return strict(Path(home)/"manuals"/"factory-v1")


def source_index(home, online=False):
    return Sources(home_cache(home), online=online)


def create(home, goal, title="", *, preferred=""):
    home=strict(ensure_home(Path(home)))
    goal=text(goal,3,18000,"需求")
    if preferred and not ref_code(preferred):
        raise ValueError("资料库卡号无效")
    parent=strict(home/"projects")
    last=max((int(p.name) for p in parent.iterdir() if p.name.isdecimal() and len(p.name)<9),default=0)
    folder=parent/f"{last+1:03d}"
    with tempfile.TemporaryDirectory(dir=home) as temp:
        stage=Path(temp)/"new"
        save_json(stage/"project.json",dict(version=4,kind="forge",name=title or "新硬件 · "+goal[:30].replace("\n"," "),
                                              goal=goal,target="待查官方资料"))
        save_json(stage/"forge.json",dict(schema=1,request=goal,created=stamp(),preferred=preferred))
        move_new(stage,folder)
    return folder


def digest(raw):
    return sha256(raw).hexdigest()


def fingerprint(obj):
    return digest(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf8"))


def body(folder,key):
    return read_json(strict(folder/(key+".json")))


def write(folder,key,value):
    save_json(strict(folder/(key+".json")),value)


def save_text(folder,key,value):
    f=strict(folder/key)
    f.parent.mkdir(parents=True,exist_ok=True)
    _atomic_text(f,value,newline="\n")


def bounded(folder,name,n=24<<20):
    f=strict(folder/name)
    if not f.is_file() or f.stat().st_size>n:
        raise ValueError("文件缺失或体积异常 · "+name)
    return f.read_bytes()


INPUTS=("project.json","forge.json","route.json","research.json","contract.json","toolchain.json",
        "design/wiring.json","design/wiring.html","使用说明.md","验收报告.md",
        "models/functional.lua","models/stress.lua","code.json")
SOURCES=(*INPUTS,*("firmware/"+n for n in SKETCH))
RESULTS=("build/firmware.elf","build/firmware.bin","build/result.json","build/qa.json","build/stress.json")


def inputs(folder):
    return {n:digest(bounded(folder,n)) for n in SOURCES if (folder/n).is_file()}


def sealed_files(folder):
    return {n:digest(bounded(folder,n,48<<20)) for n in (*SOURCES,*RESULTS)}


def note_sources(notes):
    return sorted({fact["id"] for record in notes.values() for fact in record["facts"]})


def manifest(folder):
    return dict(version=1,abi=ABI,files=sealed_files(folder),physical=False,
                image=body(folder,"build/result")["image_sha256"])


def citations(folder, study, ids=None):
    """Read only referenced local pages. Never fetch a source while browsing the library."""
    from .forge_contract import normal
    store=source_index(root(folder))
    selected = study["notes"] if ids is None else {k:study["notes"][k] for k in ids}
    index={}
    for rid in note_sources(selected):
        info,raw=store._verified(rid)
        published=study["documents"][rid]
        if any(published.get(k)!=v for k,v in info.items() if k!="accessed"):
            raise ValueError("原厂资料与项目所引版本不符 · "+rid)
        index[rid]=dict(title=info["title"],url=info["url"],pages=raw["pages"])
    for key,record in selected.items():
        if len(record["facts"])<3:
            raise ValueError(key+" 缺少可定位的事实。")
        for fact in record["facts"]:
            pages=index[fact["id"]]["pages"]
            page,anchor=fact["page"],normal(fact["anchor"])
            if not anchor or type(page)!=int or not 1<=page<=len(pages) or anchor not in normal(pages[page-1]):
                raise ValueError(f"{key} 的原文定位已失效，请重新核对所引页码。")
    return {k:dict(title=r["title"],url=r["url"],text="\n".join(r["pages"])) for k,r in index.items()}


def _crosscheck(folder, receipt, journal):
    """A valid approval binds all seven deliverables, including the sources of both suites."""
    from .forge_firmware import make_sketch
    from .forge_checks import slim
    meta=body(folder,"build/result")
    spec=body(folder,"route")
    design=body(folder,"contract")
    notes=body(folder,"research")["notes"]
    code=body(folder,"code")
    if (meta["image_sha256"]!=receipt["image"] or meta["elf_sha256"]!=receipt["files"]["build/firmware.elf"]
        or any(meta[k]!=spec[k] for k in ("fqbn","version")) or meta["abi"]!=ABI or not meta["index_verified"]
        or set(notes)!={"U1",*(d["id"] for d in spec["devices"])}
        or set(code["drivers"])!=set(notes)-{"U1"} or design["wiring"]!=body(folder,"design/wiring")):
        raise ValueError("工具链、程序或接线与核准的配置不符。")
    sketch=make_sketch(spec,[code["drivers"][d["id"]] for d in spec["devices"]],code["app"])
    if any(text.encode()!=bounded(folder,"firmware/"+name) for name,text in sketch.items()):
        raise ValueError("交付源文件与驱动或应用不符。请核对接口版本。")
    tests={k:body(folder,"build/"+k) for k in ("qa","stress")}
    if not all(t["passed"] is True and not t["failed"] and len(t["cases"])==t["scenarios"]>=4
               and all(c["passed"] is True for c in t["cases"]) for t in tests.values()):
        raise ValueError("存在未通过的测试")
    if not journal:
        return
    j=state_for(folder)
    if j.get("status")!="completed":
        raise ValueError("主理人尚未结束审批")
    cards={k:artifact(folder,j["cards"][k]) for k in SECTIONS}
    rig,final=cards["rig"],cards["final"]
    if (j["inputs"]!={n:receipt["files"][n] for n in SOURCES}
        or final["receipt"]!=fingerprint(receipt) or final["review"]["verdict"]!="approve"
        or final["review"]["fix"] or not rig["passed"] or rig["problems"]
        or not rig["sha256"]==final["sha256"]==receipt["image"]
        or cards["code"]!=code or cards["docs"]["text"].encode()!=bounded(folder,"使用说明.md")
        or any(cards["plan"][k]!=v for k,v in dict(contract=design,source=notes,board=spec).items())):
        raise ValueError("签核内容已变化，保留原文件并在副本上重新审查。")
    for key,model in [("qa","functional"),("stress","stress")]:
        if (not cards[key]["results"]==rig[key]==slim(tests[key])
            or cards[key]["source"].encode()!=bounded(folder,"models/"+model+".lua")):
            raise ValueError(key+" 场景、执行记录与核准文件不符。")


def verified(folder, *, documents=True, journal=True):
    """A receipt binds the last successful software run, not physical hardware."""
    try:
        if not is_forge(folder):
            raise ValueError("非开放硬件项目")
        receipt=body(folder,"receipt")
        if not receipt or receipt.get("version")!=1 or receipt.get("abi")!=ABI or receipt.get("physical") is not False:
            raise ValueError("尚未通过软件验收。可在协作工坊查看当前任务。")
        actual=manifest(folder)
        if actual!=receipt or actual["files"]["build/firmware.bin"]!=receipt["image"]:
            raise ValueError("输入、接线或构建结果有变动。请在副本上重新审查，原签核已失效。")
        _crosscheck(folder,receipt,journal)
        if documents:
            citations(folder,body(folder,"research"))
        return True,"交付镜像、来源与审签相符 · 实物待测"
    except (ValueError,TypeError,KeyError,OSError,AttributeError,IndexError,RuntimeError) as exc:
        return False,str(exc)[:350]


def require(folder):
    valid,why=verified(folder)
    if not valid:
        raise ValueError(why)


def library_path(home):
    return strict(Path(home)/"data"/"hardware-v1")


def _rows(folder):
    spec,notes=body(folder,"route"),body(folder,"research")
    receipt=body(folder,"receipt")
    apps=body(folder,"code")
    plan=body(folder,"contract")
    evidence=body(folder,"build/result")
    board=dict(abi=ABI,board=spec["board"],fqbn=spec["fqbn"],version=spec["version"],
               kind="board",part=spec["board"],links=spec["features"],period=spec["period"],
               tools=body(folder,"toolchain"),proof=fingerprint(receipt),image=receipt["image"],
               target=evidence["name"],project=folder.name,verified=receipt["files"]["build/qa.json"],
               conditions="软件验证通过 · 须核对板型与引脚，未在实体设备上验证")
    for i,part in enumerate([None,*spec["devices"]]):
        ident="U1" if part is None else part["id"]
        entry=dict(board,source=notes["notes"][ident])
        entry["documents"]={k:notes["documents"][k] for k in note_sources({ident:entry["source"]})}
        if part:
            driver=check_source(apps["drivers"][ident],spec,driver=True)
            entry.update(kind="driver",part=part["part"],links=part["links"],
                         api=plan["interfaces"][i-1]["api"],driver=driver,
                         driver_sha256=digest(driver.encode()),reuse=part["reuse"])
        entry["id"]=fingerprint(entry)[:24]
        yield entry


def publish(folder):
    """Commit a fully checked set in one rename. Older implementations stay available."""
    require(folder)
    location=library_path(root(folder))
    location.mkdir(parents=True,exist_ok=True)
    rows=list(_rows(folder))
    key=fingerprint(rows)
    dest=strict(location/key)
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=location) as td:
            incoming=Path(td)/"cards"
            save_json(incoming/"index.json",rows)
            move_new(incoming,dest)
    if read_json(strict(dest/"index.json"))!=rows:
        raise ValueError("资料库出现内容冲突。已保留原目录。")
    return [r["id"] for r in rows]


def inventory(home, *, full=True):
    """Only records whose source project, citations and signatures still match."""
    location=library_path(home)
    ok,issues={},[]
    if not location.is_dir():
        return ok,issues
    for path in sorted(location.iterdir(),key=lambda p:p.name):
        if not re.fullmatch("[0-9a-f]{64}",path.name):
            continue
        try:
            rows=json.loads(bounded(strict(path),"index.json",2<<20))
            if not isinstance(rows,list) or not rows or not all(isinstance(r,dict) for r in rows) or fingerprint(rows)!=path.name:
                raise ValueError("资料卡摘要失效")
            code=rows[0]["project"]
            if not isinstance(code,str) or not code.isascii() or not code.isdecimal() or len(code)>10:
                raise ValueError("资料卡索引无效")
            folder=strict(Path(home)/"projects"/code)
            if full:
                require(folder)
                if list(_rows(folder))!=rows:
                    raise ValueError("资料卡与项目审签不一致")
            elif any(not ref_code(r.get("id")) or r.get("project")!=code or
                         r.get("proof")!=fingerprint(body(folder,"receipt")) for r in rows):
                raise ValueError("目录条目缺少来源工程或签核，已忽略。")
            if any(not ref_code(r.get("id")) for r in rows):
                raise ValueError("资料卡标识不正确。")
            ok.update({r["id"]:r for r in rows})
        except (ValueError,TypeError,OSError,KeyError,IndexError,AttributeError,RuntimeError) as exc:
            issues.append(path.name[:9]+" · "+str(exc)[:180])
    return ok,issues


def cards(home):
    current,_=inventory(home)
    return [{k:v for k,v in x.items() if k in ("part","id","kind","fqbn","version","links","project","board")}
            for x in current.values()]


def shortlist(cards, *, request="", preferred="", query="", offset=0):
    """Local summaries only. Never send prior requests, descriptions or code as search hints."""
    if type(offset)!=int or offset<0 or not isinstance(query,str) or len(query)>160:
        raise ValueError("请输入简短的型号、总线或板名。")
    goal=normalize_part(request)
    key=normalize_part(query)
    if query.strip() and not key:
        raise ValueError("请用公开型号、板名、总线或卡号检索。")
    def rank(row):
        part=normalize_part(row["part"])
        return (row["id"]==preferred, row["id"] in goal, part==key,
                part in goal, len(part) if part in goal else 0,
                normalize_part(row["board"]) in goal, row["id"])
    def found(row):
        return not key or any(key in normalize_part(word) for word in
                               (row["id"],row["part"],row["board"],row["fqbn"],*row["links"]))
    ranked=sorted(filter(found,cards.values()),key=rank,reverse=True)
    page=[{k:r[k] for k in ("id","kind","part","board","fqbn","version","links","period")}
          for r in ranked[offset:offset+32]]
    end=offset+len(page)
    return dict(total=len(ranked),rows=page,offset=offset,next_offset=end if end<len(ranked) else None)


def catalogue(home):
    """Searchable local index only. It never authorizes a driver for reuse."""
    rows={}
    try:
        lookup,_=inventory(home,full=False)
        lib=source_index(home)
    except (TypeError,OSError,ValueError,RuntimeError):
        return rows
    for record in lookup.values():
        try:
            spec=record["part"]
            project=record["project"]
            item=record["source"]
            # Only expose a validated manufacturer URL to the legacy manual viewer.
            first=item["facts"][0]["id"]
            meta=lib._metadata(first)
            kind="主控" if record["kind"]=="board" else "驱动"
            key=spec+" · "+project+" · "+record["id"][:6]
            rows[key]=dict(type=kind+" · 原厂资料索引",pdf="",url=meta["url"],
                voltage="查工程 "+project+" 的接线图和原厂引脚表，跨板复用须重新核对供电、电平和地址。",
                pins=" / ".join(map(str.upper,record["links"]))+"    "+record["target"],
                note=str(item["summary"])[:520]+"\n从硬件资料库复用时将重新核对文件与签核。")
        except (KeyError,AttributeError,IndexError,ValueError,RuntimeError,OSError,TypeError):
            continue
    return rows
