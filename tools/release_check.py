"""Audit only tracked files or a source ZIP. Report file and rule, never matching credentials."""
from __future__ import annotations

import argparse
import ast
import collections
import io
import json
import math
from pathlib import Path,PurePosixPath
import posixpath
import re
import stat
import struct
import subprocess
from urllib.parse import unquote
import zipfile
import zlib

ROOT=Path(__file__).resolve().parents[1]
TEXT={".cpp",".ino",".cjs",".ini",".py",".csv",".svg",".c",".h",".ld",".md",".txt",".ps1",".json",".cmd",".epcb2",".tsv"}
FIXED={".gitignore",".gitattributes","LICENSE","assets/io-report.html","assets/studio.html","assets/gallery.html","assets/forge-trace.html","assets/forge-wiring.html"}
REQUIRED={"lab/case_edits.py","docs/OPEN_IO.md","firmware/io_driver.c","lab/io_plan.py","lab/io_fixture.py","assets/io-report.html","README.md","LICENSE","CHANGELOG.md","CONTRIBUTING.md","SECURITY.md","THIRD_PARTY.md","main.py",
          "bench.py","install.cmd","start.cmd","requirements-core.txt","requirements-lab.txt",
          "requirements.txt","requirements-mcp.txt","integrations/benchlab/SKILL.md","integrations/bench_mcp.py",
          "projects/001/project.json","projects/002/project.json","docs/INSTALL_AGENT.md",
          "docs/TESTS.md","docs/BASELINE.md","docs/INSTALL.md","docs/USAGE.md","docs/FORMAT.md",
          "docs/INTEGRATIONS.md","docs/dependencies.tsv","examples/four-stage.json","examples/module-carrier.json"}
REQUIRED.update({"assets/studio.html","docs/images/team.png","docs/TEAM.md","tools/crew_check.py","tools/crew_stub.py",
                 "lab/observer.py","lab/observer_panel.py","lab/workshop_art.py","lab/team.py","lab/team_link.py","lab/team_ui.py",
                 "lab/team_project.py","lab/team_contract.py","lab/team_store.py","lab/team_views.py","lab/team_replay.py",
                 "lab/blackbox.py","lab/acceptance.py","lab/challenge.py","tests/test_team.py","tests/test_bridge.py",
                 "tests/test_acceptance.py","tests/test_snapshot.py","tests/test_challenge.py"})
REQUIRED.update({"lab/targets.py","lab/selection.py","lab/target_ui.py","lab/target_tools.py","lab/board_art.py",
                 "lab/target_build.py","lab/target_image.py","lab/target_cpu.py","lab/target_setup.py","lab/target_kit.py",
                 "lab/target_check.py","tools/boards_check.py","tools/setup_boards.py","tools/avr_tick.cjs",
                 "tools/preview.py","assets/gallery.html","docs/images/analog.png","docs/images/clock-trial.png",
                 "firmware/ports/avr.ino","firmware/ports/c3.cpp","firmware/ports/pico.c","firmware/ports/CMakeLists.txt",
                 "firmware/ports/platformio.ini","firmware/ports/sampled.c","tests/test_board_cpu.py","tests/test_board_clock.py",
                 "tests/test_setup_boards.py","tests/test_board_workflow.py","tests/test_board_options.py","tests/test_targets.py",
                 "tests/test_analog_cpu.py","docs/BOARDS.md","docs/images/boards.png","docs/MULTI_BOARD_TESTS.md"})
REQUIRED.update({f"lab/forge_{m}.py" for m in (
    "agent","avr","bus","checks","contract","cpu","elf","exchange","firmware","model","pinmap","probe","report",
    "sdk","sources","store","team","trial","ui","wiring")})
REQUIRED.update({f"tests/test_forge_{m}.py" for m in ("avr","core","delivery","pinmap","sdk","sources","wiring")})
REQUIRED.update({"tools/forge_avr.cjs","tools/forge_worker.py","tools/check_forge_pages.py","tools/forge_showcase.py","assets/forge-trace.html",
                 "assets/forge-wiring.html","firmware/forge/bench.cpp","firmware/forge/bench.h","docs/OPEN_HARDWARE.md",
                 "docs/FORGE_PINMAP.md","docs/FORGE_SDK.md","docs/FORGE_SOURCES.md","docs/FORGE_WIRING.md",
                 "docs/HARDWARE_TESTS.md","docs/images/discover.png","docs/images/forge-trace.png"})
SKIP={".bench-team","data","photos","backups","manuals","samples","build","exports","revisions","sessions","systems","__pycache__",
      ".agents",".codex",".git",".venv",".check",".pytest_cache"}
PRIVATE=re.compile(r"(?i)(?:\.env.*|\.netrc|id_rsa|credentials.*|chat.*\.json|auth\.json|inventory\.json|quotes\.json|"
                   r"journal\.json|audit-source\.json|assembly-check\.json|field-check\.json|format-check\.json|decision\.json|offline\.csv)")
DENY={
    "absolute profile path":r"(?i)(?:[a-z]:[\\/]+(?:users|documents and settings)[\\/]+|/(?:home|Users)/[\w.-]+/)",
    "private key block":r"-----BEGIN (?:OPENSSH |RSA |EC |ENCRYPTED )?PRIVATE KEY-----",
    "literal credential":r"""(?i)(?:[a-z_]*api[_-]?key|access_token|refresh_token|password|authorization)\s*['"]?\s*[:=]\s*['"][a-z0-9./+_=-]{10,}""",
    "known token prefix":r"(?i)\b(?:gh[oprsu]_|github_pat_|sk-(?:proj-|svcacct-)?|AKIA)[A-Za-z0-9_-]{18,}",
    "bearer token":r"(?i)\bbearer\s+[\w+/\-=.]{16,}",
    "URL userinfo":r"https?://[^/\s\"'<>]{1,130}:[^/\s\"'<>]{1,130}@",
    "local file URI":r"(?i)file:///(?:[a-z]:/|home/|users/)",
    "saved target identifiers":r"""(?i)['"](?:uid|sn|serialnumber)['"]\s*:\s*['"][a-f0-9]{20,}"""
}


def ensure(ok,why):
    if not ok:raise ValueError(why)


def png(data):
    ensure(data.startswith(b"\x89PNG\r\n\x1a\n"),"bad PNG")
    off=8;seen=False
    while off<len(data):
        size,kind=struct.unpack(">I4s",data[off:off+8])
        chunk=data[off+4:off+size+8]
        crc=struct.unpack(">I",data[off+8+size:off+12+size])[0]
        ensure(zlib.crc32(chunk)==crc,"PNG CRC")
        ensure(kind not in (b"tEXt",b"zTXt",b"iTXt",b"eXIf"),"PNG metadata requires review")
        off+=size+12
        if kind==b"IDAT":seen=True
        if kind==b"IEND":
            ensure(seen and off==len(data),"PNG trailing bytes")
            return
    raise ValueError("unfinished PNG")


def mesh(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        ensure(1<=len(z.filelist)<=100 and sum(f.file_size for f in z.filelist)<128*1024**2,"unexpected mesh size")
        for f in z.filelist:
            ensure(re.fullmatch(r"[a-zA-Z0-9_-]+\.npy",f.filename),"unexpected mesh member")
            buf=z.read(f)
            ensure(buf[:8]==b"\x93NUMPY\x01\x00","unexpected mesh type")
            n=int.from_bytes(buf[8:10],"little")
            ensure(n<2048,"unexpected mesh array")
            header=ast.literal_eval(buf[10:10+n].decode("ascii").strip())
            ensure(header.get("descr") in ("<f4","<f8","<i4","|u1"),"unexpected mesh dtype")
            ensure(len(buf)==10+n+math.prod(header["shape"])*int(header["descr"][-1]),"mesh byte count")


def files_from_git():
    out=subprocess.check_output(["git","ls-files","--stage","-z"],cwd=ROOT)
    for entry in out.rstrip(b"\0").split(b"\0"):
        if not entry:continue
        status,name=entry.split(b"\t",1)
        ensure(status.split()[0] in (b"100644",b"100755"),"links not allowed")
        path=name.decode("utf8")
        f=ROOT/path
        ensure(f.resolve()==f and f.is_file(),"absent file or filesystem link")
        yield path,f.read_bytes()


def files_from_zip(path):
    with zipfile.ZipFile(path) as z:
        ensure(len(z.filelist)<3000 and sum(f.file_size for f in z.filelist)<256*1024**2,"archive limits")
        for item in z.filelist:
            name=item.filename
            ensure(not stat.S_ISLNK(item.external_attr >> 16) and item.orig_filename==name,"archive link or invalid name")
            ensure(name.startswith("BenchLab-Studio/") and "\\" not in name and ".." not in name.split("/"),"archive path")
            if not item.is_dir():yield name.split("/",1)[1],z.read(item)


def audit(entries):
    issues=[];names=set();lower=set();links=[]
    counted=collections.Counter();total=0
    for name,data in entries:
        path=PurePosixPath(name)
        try:
            ensure(name.casefold() not in lower and path.as_posix()==name and not path.is_absolute(),"path collision")
            names.add(name);lower.add(name.casefold());total+=len(data)
            ensure(not SKIP.intersection(path.parts) and not PRIVATE.fullmatch(path.name),"private file")
            if path.parts[0]=="projects":ensure(path.parts[1] in ("001","002"),"unexpected project")
            if path.suffix==".png":
                png(data);counted["PNG"]+=1;continue
            if path.suffix==".npz":
                ensure(re.fullmatch(r"projects/002/views/(?:bb|pcb)-mesh.npz",name),"unexpected NPZ")
                mesh(data);counted["mesh"]+=1;continue
            if name=="assets/bench.ico":
                ensure(data[:4]==b"\x00\x00\x01\x00" and len(data)<500000 and b"Users" not in data,"bad icon")
                counted["icon"]+=1;continue
            ensure(path.suffix in TEXT or name in FIXED,"unrecognised type")
            text=data.decode("utf-8-sig")
            ensure("\x00" not in text,"binary content")
            for check,pattern in DENY.items():ensure(not re.search(pattern,text),check)
            if path.suffix==".json":json.loads(text)
            if path.suffix==".py":compile(text,name,"exec")
            if path.suffix==".md":
                for link in re.findall(r"!?\[[^\]\n]*\]\(([^)\s]+)\)",text):
                    if link.startswith(("https://","#")):continue
                    relative=unquote(link.split("#")[0])
                    links.append((name,posixpath.normpath(posixpath.join(str(path.parent),relative))))
            counted["text"]+=1
        except Exception as exc:
            issues.append((name,str(exc)[:104] if isinstance(exc,ValueError) else type(exc).__name__))
    issues.extend((n,"required file absent") for n in sorted(REQUIRED-names))
    issues.extend((src,"missing local link "+dest) for src,dest in links if dest not in names)
    if issues:
        for n,why in issues:print("CHECK",n,why)
        raise ValueError(f"{len(issues)} release checks failed")
    print("PASS",len(names),"files",dict(counted),total,"bytes")
    print("PASS",len(links),"local documentation links / required files / paths / selected credential patterns")
    print("Review screenshots, hardware rights and publication authorization separately.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive",nargs="?",type=Path)
    args=p.parse_args()
    audit(files_from_zip(args.archive) if args.archive else files_from_git())
