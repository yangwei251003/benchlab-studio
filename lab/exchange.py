"""Import a curated source snapshot. Reviewable data only, no execution or overwrite."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from .fsops import move_new
import re
import shutil
import stat
import tempfile
import zipfile

from .assembly import Model, ident, validate_prices
from .board import layout
from .config import BASE, HOME, ensure_home
from .hardware import digest, stamp
from .pipeline import allocate, validate_consistency
from .spec import DEVICE
from .workspace import read_json, save_json

ROOTS = {"project.json","circuit.json","io.json","scenarios.json","board.json","assembly.json","prices.json","checks.json","bom.csv","装配与验收.md","需求与验证.md"}
SAMPLE = {"tag":"001","agv":"002"}
ALLOWED_EXTRA = {
    "交接说明.md","SHA256.json","wiring.svg","runtime/start.c","runtime/bench.h","runtime/f103.ld",
    "runtime/avr.ino","runtime/pico.c","runtime/CMakeLists.txt","runtime/c3.cpp","runtime/platformio.ini",
    "design/netlist.json","design/board.epcb2","design/schematic.svg","design/pcb.svg","design/pads.csv",
    "build/receipt.json","build/simulation.json","build/trace.csv","build/drive.json",
    "materials/bb.csv","materials/pcb.csv"
}
SOURCE = re.compile(r"firmware/[a-zA-Z_][a-zA-Z_0-9-]{0,50}\.[ch]")
VIEW = re.compile(r"views/(bb|pcb)-((hero|under|detail)\.(json|png)|mesh\.npz)")
NOTES = re.compile(r"[\w-]{1,60}\.md")
MAX = 64 * 1024**2


def inspect_package(file):
    path=Path(file)
    if not path.is_file() or not 0<path.stat().st_size<MAX:
        raise ValueError("交接包须为小于 64 MiB 的 BenchLab ZIP 文件。")
    result={}
    try:
        with zipfile.ZipFile(path) as z:
            infos=z.infolist()
            if not 1<len(infos)<=256 or sum(i.file_size for i in infos)>MAX:
                raise ValueError("交接包文件数量或展开大小超过限制。")
            seen=set()
            for i in infos:
                name=i.filename
                if (name!=i.orig_filename or name.casefold() in seen or i.flag_bits&1 or stat.S_ISLNK(i.external_attr>>16)
                    or Path(name).is_reserved() or i.is_dir() or not (
                    name in ROOTS or name in ALLOWED_EXTRA or SOURCE.fullmatch(name) or VIEW.fullmatch(name) or NOTES.fullmatch(name))):
                    raise ValueError("交接包有重复、链接或不支持的文件。")
                seen.add(name.casefold())
                if not (VIEW.fullmatch(name) or name in ALLOWED_EXTRA) and i.file_size>512*1024:
                    raise ValueError("单个源文件不能超过 512 KiB。")
                if name=="SHA256.json" and i.file_size>65536:
                    raise ValueError("摘要清单过大。")
                result[name]=z.read(i)
    except (zipfile.BadZipFile,RuntimeError,NotImplementedError) as exc:
        raise ValueError("交接包无法读取。请用原项目重新导出。") from exc
    if not {"SHA256.json","project.json","交接说明.md"}<=result.keys():
        raise ValueError("缺少交接说明、项目信息或摘要清单。")
    hashes=json.loads(result.pop("SHA256.json"))
    if not isinstance(hashes,dict) or {k:digest(v) for k,v in result.items()}!=hashes:
        raise ValueError("交接包摘要不符。请重新获取完整文件。")
    return result


def restore(file,home=HOME):
    """Only restore editable inputs. Discard incoming receipts, traces, runtimes and media."""
    if Path(file).is_file() and Path(file).stat().st_size<=MAX:
        try:
            with zipfile.ZipFile(file) as z:
                hardware="benchlab-hardware.json" in z.namelist()
        except zipfile.BadZipFile as exc:
            raise ValueError("请提供有效的 BenchLab ZIP 文件。") from exc
        if hardware:
            from .forge_exchange import restore as receive
            return receive(file,home)
    payload=inspect_package(file)
    info=json.loads(payload["project.json"])
    if not isinstance(info,dict) or not all(isinstance(info.get(k),str) for k in ("name","goal","target","kind")):
        raise ValueError("项目信息不完整。")
    if not 1<=len(info["name"].strip())<=90 or len(info["goal"])>8000:
        raise ValueError("项目说明长度异常。")
    kind=info["kind"]
    if kind not in ("tag","agv","controller","passive","generic","study"):
        raise ValueError("当前版本不识别该项目类型。")
    has_src=kind not in ("study","passive")
    if has_src:
        from .targets import board
        b=board(info.get("board","f103"))
        if (info["target"].replace(" ","")!=b.name.replace(" ","") or "firmware/main.c" not in payload
            or (not b.legacy and (kind!="generic" or "io.json" not in payload))):
            raise ValueError("目标型号或入口文件不符合板卡要求。")
    home=ensure_home(Path(home))
    dest=allocate(home)
    with tempfile.TemporaryDirectory(dir=home) as scratch:
        tmp=Path(scratch)/"source"
        tmp.mkdir()
        for name,value in payload.items():
            if name in ALLOWED_EXTRA or VIEW.fullmatch(name):continue
            if not has_src and SOURCE.fullmatch(name):
                raise ValueError("无 MCU 工程不能携带待编译固件。")
            if name in ("firmware/bench.h","firmware/start.c"):raise ValueError("不导入共享启动文件。")
            text=value.decode("utf-8-sig")
            if "\0" in text:raise ValueError("源文件含有非文本数据。")
            if name.endswith(".json"):json.loads(text)
            if name=="bom.csv":
                for row in csv.reader(io.StringIO(text)):
                    if any(cell.lstrip().startswith(("=","+","-","@")) for cell in row):
                        raise ValueError("材料表含有不支持的公式字段。")
            dst=tmp/name
            dst.parent.mkdir(exist_ok=True)
            dst.write_bytes(value)
        if (tmp/"scenarios.json").exists() and not (tmp/"io.json").exists():
            raise ValueError("回放场景缺少对应的 I/O 工程定义。")
        if (tmp/"io.json").exists():
            from .io_plan import confirm_io
            from .io_fixture import validate
            cfg=confirm_io(tmp,complete=False)
            if (tmp/"scenarios.json").exists():validate(cfg.spec,read_json(tmp/"scenarios.json"))
        if (tmp/"checks.json").exists():
            from .field import validate_checks
            validate_checks(read_json(tmp/"checks.json"))
        if kind in ("controller","passive"):
            validate_consistency(tmp)
        elif kind in SAMPLE:
            src=BASE/"projects"/SAMPLE[kind]
            for name in ("board.json","assembly.json"):
                if read_json(tmp/name)!=read_json(src/name):
                    raise ValueError("专用装配数据与本机模型版本不符。请核对来源版本。")
            shutil.copytree(src/"views",tmp/"views")
            if (src/"wiring.svg").is_file():shutil.copyfile(src/"wiring.svg",tmp/"wiring.svg")
            Model(tmp)
        else:
            if (tmp/"board.json").is_file():layout(read_json(tmp/"board.json"))
            if (tmp/"assembly.json").is_file():Model(tmp)
        if (tmp/"prices.json").exists():
            rows=validate_prices(read_json(tmp/"prices.json"))
            save_json(tmp/"inventory.json",{ident(row):False for row in rows})
        save_json(tmp/"decision.json",dict(brief=dict(goal=info["goal"]),at=stamp(),
                  chosen=dict(name="交接包导入 · 需本地复核",detail="已验证文件一致性。未继承库存、外部程序、旧仿真和实测记录。")))
        move_new(tmp,dest)
    return dest
