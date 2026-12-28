"""Verifiable input/output receipts. No USB or outbound calls in this module."""
from __future__ import annotations

from pathlib import Path
import json
from .hardware import digest, current_build, input_digest, stamp
from .config import BASE


def fingerprint(folder, includes):
    data=[]
    for file in includes:
        path=folder/file
        if path.is_file():data.append([file,digest(path.read_bytes())])
        else:data.append([file,None])
    return digest(json.dumps(data,sort_keys=True,ensure_ascii=False).encode())


def revision(folder):
    """Exclude private stock, receipts and wall-clock time from simulation inputs."""
    files=["project.json","circuit.json","assembly.json","board.json","prices.json","bom.csv","checks.json"]
    result=[fingerprint(folder,files)]
    if (folder/"io.json").is_file():
        result.append(fingerprint(folder,["io.json","scenarios.json","装配与验收.md"]))
        result.append(fingerprint(BASE,["lab/io_plan.py","lab/io_firmware.py","lab/io_fixture.py","firmware/io_driver.c"]))
        from .targets import project_board
        b=project_board(folder)
        result.append(fingerprint(BASE,["lab/targets.py"]))
        if not b.legacy:
            result.append(fingerprint(BASE,["lab/target_cpu.py","lab/target_build.py","lab/target_image.py"]+
                          (["tools/avr_tick.cjs"] if b.backend=="avr" else [])))
    if (folder/"firmware").is_dir():
        result.append(input_digest(folder))
    result.append(fingerprint(BASE,["lab/"+s+".py" for s in
        ("evidence","assembly","board","circuit","harness","spec","fwgen","fixture","hardware",
         "agv","electrical","closedloop","sim","dryrun","inspect_board","field","pipeline")]))
    return digest(json.dumps(result).encode())


BOARD_FILES=["design/"+n for n in ("board.epcb2","pcb.svg","schematic.svg","netlist.json","pads.csv")]


def board_stamp(folder):
    return fingerprint(folder,BOARD_FILES+["board.json","assembly.json","circuit.json","prices.json","bom.csv"])


def artifacts(folder):
    include=list(BOARD_FILES)
    include.extend(['build/simulation.json','build/trace.csv'])
    if (folder/"firmware").is_dir():
        from .target_build import artifacts as firmware_outputs
        from .targets import project_board
        b=project_board(folder)
        if not b.legacy:include.append("build/result.json")
        include.extend("build/"+n for n in firmware_outputs(b))
    if (folder/"build/drive.json").exists():include.append("build/drive.json")
    return fingerprint(folder,include)


def receipt(folder,summary):
    from .workspace import save_json
    proof=dict(input=revision(folder),output=artifacts(folder),at=stamp(),summary=summary,source="software")
    save_json(folder/"build/receipt.json",proof)
    return proof


def check(folder):
    """Never interpret a legacy simulation, a log string or operator ticks as a run."""
    from .workspace import read_json
    try:
        if (folder/"forge.json").is_file():
            from .forge_store import verified
            return verified(folder)
        proof=read_json(folder/"build/receipt.json",{})
        if not proof:return False,"尚未运行当前工程的完整软件验证"
        if proof.get("source")!="software" or proof["input"]!=revision(folder):
            return False,"输入已变更，请重跑软件验证"
        if proof["output"]!=artifacts(folder):
            return False,"检查产物已变更或缺失，请重新验证"
        if (folder/"firmware").is_dir() and not current_build(folder):
            return False,"二进制与源码不符，请重新编译并验证"
        return True,proof["summary"]
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return False,"验证记录不完整，请重新运行"


def hardware_evidence(folder, data):
    """Only called by the real deploy branch after verified write and live heartbeat."""
    from .workspace import save_json
    from .targets import project_board
    if not project_board(folder).legacy:raise ValueError("此板卡不能登记 SWD 证据。")
    save_json(folder/"data"/"readback.json",dict(at=stamp(),revision=revision(folder),
              source="SWD",operation="deploy",first=data.get("first"),last=data.get("tick"),
              detail=data.get("detail",""),binary=digest((folder/"build/app.bin").read_bytes())))


def hardware_status(folder):
    from .workspace import read_json
    try:
        if read_json(folder/"project.json",{}).get("kind") in ("passive","study","forge"):return "未实测"
        data=read_json(folder/"data/readback.json",{})
        from .targets import project_board
        if not project_board(folder).legacy:return "未自动读回 · 须使用外部工具实测"
        if data.get("source")!="SWD" or data.get("operation")!="deploy":return "未实测"
        if data["revision"]!=revision(folder) or not current_build(folder) or data["binary"]!=digest((folder/"build/app.bin").read_bytes()):
            return "实测记录已过期"
        if not 0 < ((data["last"]-data["first"]) & 0xffffffff) < 100000:return "心跳待复核"
        return "写入与心跳已读回，现场效果待确认"
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return "实测记录待复核"
