"""Minimal, deterministic board packages. Compare bytes without extracting a supplied ZIP."""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import re
import tempfile
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from .evidence import check
from .fsops import move_new
from .hardware import current_build, digest, stamp
from .target_build import ESP_FILES
from .target_image import check_hex, esp_manifest, uf2
from .targets import project_board
from .workspace import read_json


def payload(folder):
    """Return a matched release. No ELF, serial, username, journal, personal prices or credentials."""
    b=project_board(folder)
    if b.legacy:
        raise ValueError("F103 仅通过原有受保护的 SWD 流程交付。此处无法生成带目标重定位的镜像。")
    ok,note=check(folder)
    if not ok:raise ValueError(note+"。请先完成当前工程的软件验证。")
    build=folder/"build"
    receipt=(build/"receipt.json").read_bytes()
    report=read_json(build/"result.json")
    if not current_build(folder,report):
        raise ValueError("固件与工程不匹配，请重新验证。")

    def read(name):
        f=build/name
        if f.resolve()!=f or not f.is_file():raise ValueError("构建目录不可使用链接或不完整文件。")
        value=f.read_bytes()
        if report["files"].get(name)!=digest(value):raise ValueError("构建产物已改变，请重新验证。")
        return value

    binary=read("app.bin")
    if b.backend=="avr":
        files={"app.hex":read("app.hex")}
        check_hex(files["app.hex"].decode("ascii"),binary,0)
        method=f"仅含应用 HEX，不含引导程序。Arduino CLI 板型 {b.fqbn}。"
    elif b.backend=="pico":
        files={"app.uf2":read("app.uf2")}
        if files["app.uf2"]!=uf2(binary):raise ValueError("UF2 与回放固件不同。")
        method="仅含适用于 RP2040 原版 Pico 的应用 UF2。请勿混用 Pico 2 或其他板卡。"
    elif b.backend=="pio":
        files={n:read(n) for n in ("flash.json",*ESP_FILES)}
        if json.loads(files["flash.json"])!=esp_manifest(build,ESP_FILES):raise ValueError("ESP 分区清单与交付文件不同。")
        method="请核对 flash.json、4 MB 分区与四份二进制的独立偏移。清单只供核对，不能由工作台自动下发。"
    else:
        raise ValueError("尚无交付配方。")
    # Refuse recognizable build paths, including Windows and common POSIX profile paths.
    for data in (binary,*files.values()):
        if re.search(rb"(?i)(?:[a-z]:[\\/](?:users|documents and settings)[\\/]|/(?:users|home)/)[^\x00-\x1f]{1,128}[\\/]",data):
            raise ValueError("固件仍包含本机用户目录。请核对工具链路径映射并重新编译。")
    manifest=dict(format=1,board=b.key,model=b.name,chip=b.chip,tool=b.tool,source_sha256=report["source_sha256"],
                  application_sha256=digest(binary),physical=False,
                  files={n:dict(bytes=len(v),sha256=digest(v)) for n,v in files.items()})
    files["manifest.json"]=(json.dumps(manifest,ensure_ascii=True,sort_keys=True,indent=2)+"\n").encode("ascii")
    files["README.txt"]=("\n".join([
        "BenchLab Studio    /    "+b.name+"    /    "+b.tool,
        "",method,b.boot,b.source,"",
        "软件回放已通过。"+b.boundary,
        "未连接设备，未写入、未校验实物，未验证接线、功率或机构。",
        "上板前核对准确型号、接线、电源和原程序备份，隔离动力负载。文件包不授予写入权限。",
        "manifest.json 记录源文件、应用镜像及交付文件的摘要，不是数字签名。请与原工程重新核对。",
        "仅用于本地交付。转发请先审查工程内容、工具链及所链接框架的再分发许可。",""])).encode("utf8")
    if receipt!=(build/"receipt.json").read_bytes() or not check(folder)[0]:
        raise ValueError("验证依据已变化，请重新检查。")
    buf=BytesIO()
    with ZipFile(buf,"w",compression=ZIP_STORED) as archive:
        for key,value in sorted(files.items()):
            entry=ZipInfo(key)
            entry.create_system=3
            entry.external_attr=0o100644<<16
            archive.writestr(entry,value)
    return b,buf.getvalue()


def package(folder,compare=None):
    folder=Path(folder).absolute()
    b,data=payload(folder)
    if compare is not None:
        path=Path(compare)
        if not path.is_file() or path.stat().st_size!=len(data):
            raise ValueError("固件包长度与当前工程不一致。请核对板型、版本和文件。")
        with path.open("rb") as f:
            if f.read(len(data)+1)!=data:raise ValueError("固件包与当前工程不同，请勿使用。")
    else:
        dest=folder/"exports"
        if dest.resolve()!=dest:raise ValueError("请使用本地真实目录导出固件包。")
        dest.mkdir(exist_ok=True)
        path=dest/("firmware-"+b.key+"-"+stamp()+".zip")
        with tempfile.TemporaryDirectory(dir=dest) as stage:
            f=Path(stage)/path.name
            f.write_bytes(data)
            if f.read_bytes()!=data:raise ValueError("暂存文件读回不一致。")
            move_new(f,path)
    return dict(file=str(path),board=b.key,sha256=digest(data),matched=True,physical=False)
