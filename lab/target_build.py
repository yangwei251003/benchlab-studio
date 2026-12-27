"""Allow-listed cross-build recipes. Never execute a project-supplied build script."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from .assistant import FLAGS, local_diagnostic
from .config import BASE
from .fsops import replace_file
from .hardware import digest, input_digest, stamp
from .target_image import check_hex, load_elf, uf2
from .target_tools import require, ESP_PLATFORM, PIO_VERSION, MANAGED


PORTS = BASE/"firmware/ports"


def shared(b):
    assets = {"avr":["avr.ino"], "pio":["c3.cpp","platformio.ini"], "pico":["pico.c","CMakeLists.txt"]}
    return [PORTS/n for n in ("sampled.c",*assets[b.backend])]


ESP_FILES = {"bootloader.bin":0, "partitions.bin":0x8000, "boot_app0.bin":0xe000, "app.bin":0x10000}


def artifacts(b):
    if b.backend=="pio":return ["app.elf","flash.json",*ESP_FILES]
    return ["app.bin","app.elf","app.hex"] + (["app.uf2"] if b.backend=="pico" else [])


def _execute(cmd, cwd, env, timeout=125):
    try:
        p = subprocess.run([str(arg) for arg in cmd], cwd=cwd, env=env, capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=timeout, creationflags=FLAGS)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"构建超过 {timeout} 秒。检查 SDK、磁盘和工具进程，已保留工程，请重试。") from exc
    out = (p.stdout+p.stderr).decode("utf8", "replace").strip()
    if p.returncode:
        lines = [line for line in out.splitlines() if len(line)<760 or "error:" in line.lower()]
        error = next((i for i,l in enumerate(lines) if "error:" in l.lower()), max(0,len(lines)-10))
        summary = "\n".join(lines[error:error+12])[:1450]
        raise ValueError(Path(cmd[0]).name+" 构建失败，请按诊断修复后继续。\n"+local_diagnostic(summary, cwd))
    return out


def _pico(d, root, src, env):
    env["PICO_SDK_PATH"] = Path(d["Pico SDK"]).as_posix()
    env["PICO_TOOLCHAIN_PATH"] = Path(d["arm-none-eabi-gcc"]).parents[1].as_posix()
    env["PATH"] = os.pathsep.join([str(Path(d["arm-none-eabi-gcc"]).parent),
                                    str(Path(d["Ninja"]).parent),env.get("PATH","")])
    for name in ("CMAKE_TOOLCHAIN_FILE", "PICO_PLATFORM", "PICO_BOARD", "PICO_SDK_FETCH_FROM_GIT",
                 "PICO_SDK_FETCH_FROM_GIT_PATH", "PICO_COMPILER"):
        env.pop(name, None)
    for name in ("pico.c", "CMakeLists.txt"):
        shutil.copyfile(PORTS/name,src/name)
    cmake = d["CMake"]
    compiler = _execute([d["arm-none-eabi-gcc"], "--version"],root,env).splitlines()[0]
    logs = _execute([cmake, "-S", "carrier", "-B", "out", "-G", "Ninja",
                     "-DCMAKE_MAKE_PROGRAM="+Path(d["Ninja"]).as_posix(),
                     "-DCMAKE_BUILD_TYPE=Release", "-DPICO_PLATFORM=rp2040", "-DPICO_BOARD=pico",
                     "-DPICO_NO_PICOTOOL=1", "-DPICO_SDK_FETCH_FROM_GIT=OFF"],root,env)
    _execute([cmake, "--build", "out", "--parallel", str(min(8,os.cpu_count() or 2))], root, env)
    shutil.copyfile(root/"out/app.elf", root/"app.elf")
    sdk = Path(d["Pico SDK"],"pico_sdk_version.cmake").read_text(encoding="utf8")
    version = ".".join(re.findall(r"set\(PICO_SDK_VERSION_(?:MAJOR|MINOR|REVISION)\s+(\d+)",sdk))
    return d["arm-none-eabi-objcopy"], "Pico SDK "+version+" · "+compiler


def _arduino(d, b, root, src, env):
    shutil.copyfile(PORTS/"avr.ino",src/"carrier.ino")
    cli = d["Arduino CLI"]
    data=Path(d["arduino:avr"]).parents[4]
    if data==(MANAGED/"arduino-data").resolve():
        env.update(ARDUINO_DIRECTORIES_DATA=str(data),ARDUINO_DIRECTORIES_USER=str(MANAGED/"arduino-user"),
                   ARDUINO_DIRECTORIES_DOWNLOADS=str(data/"staging"))
    version = _execute([cli, "version"],root,env,20).splitlines()[0]
    _execute([cli,"compile","--fqbn",b.fqbn,"--build-path",root/"out","--jobs","4",
              "--build-property","compiler.c.extra_flags=-Wall -Wextra -Werror",
              "--build-property","compiler.c.elf.extra_flags=-Wl,-Map,app.map",
              "--no-color","--clean",src], root,env)
    shutil.copyfile(root/"out/carrier.ino.elf",root/"app.elf")
    return d["avr-objcopy"], version+" · arduino:avr "+Path(d["arduino:avr"]).name


def _pio(d, root, src, env):
    core = Path(d["Espressif32 "+ESP_PLATFORM])
    cli = d["PlatformIO"]
    # Environment must not redirect builds into an existing PlatformIO project,
    # or inject extra flags, local libraries, Python packages or scripts.
    env={k:v for k,v in env.items() if not k.upper().startswith(("PLATFORMIO_", "PIO_", "PYTHON"))}
    env.update(PLATFORMIO_CORE_DIR=str(core),PLATFORMIO_BUILD_CACHE_DIR=str(core/"bench-cache"),
               PLATFORMIO_SETTING_ENABLE_TELEMETRY="No",PLATFORMIO_SETTING_CHECK_PROJECT_LIBDEPS="No",
               PYTHONUTF8="1")
    shutil.copyfile(PORTS/"c3.cpp",src/"board.cpp")
    shutil.copyfile(PORTS/"platformio.ini",root/"platformio.ini")
    version=_execute([cli,"--version"],root,env,20).strip()
    if not version.endswith(PIO_VERSION):
        raise ValueError("需 PlatformIO Core "+PIO_VERSION+"，请按主控安装指南恢复独立工具环境。")
    _execute([cli,"run","-e","esp32c3","-j",str(min(8,os.cpu_count() or 2))],root,env,240)
    files=root/".pio/build/esp32c3"
    for suffix in ("bin","elf"):
        shutil.copyfile(files/("firmware."+suffix),root/("app."+suffix))
    for name in ("bootloader.bin","partitions.bin"):shutil.copyfile(files/name,root/name)
    shutil.copyfile(core/"packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin",
                    root/"boot_app0.bin")
    from .target_image import esp_manifest
    manifest=esp_manifest(root,ESP_FILES)
    (root/"flash.json").write_text(json.dumps(manifest,indent=2),encoding="ascii")
    return None,version+" · Espressif32 "+ESP_PLATFORM+" · Arduino 4.0.0"


def build(folder, b, out):
    from .io_plan import confirm_io
    from .hardware import checked_sources
    from .team_contract import code_of
    d = require(b,build_only=True)
    confirm_io(folder,complete=False)
    src = folder/"firmware"
    files = {"main.c", "logic.c", "io.h"}
    if {p.name for p in src.iterdir() if p.suffix.lower() in (".c",".h")} != files:
        raise ValueError("须有完整的 io_plan、io.h、main.c 与 logic.c。板卡适配器不接受其它源文件。")
    checked_sources(folder)
    code_of((src/"logic.c").read_text(encoding="utf-8-sig"),
            json.loads((folder/"io.json").read_text(encoding="utf8")))
    inputs = input_digest(folder)
    start = time.perf_counter()
    env = dict(os.environ, SOURCE_DATE_EPOCH="1704067200")
    # A fresh private short directory avoids passing user names or CMake projects
    # from the open experiment into the compiler, and avoids Windows MAX_PATH.
    with tempfile.TemporaryDirectory(prefix="bl-") as tmp:
        root = Path(tmp)
        source = root/"carrier"
        source.mkdir()
        for name in files:
            shutil.copyfile(src/name,source/name)
        if b.backend=="avr":
            obj, version = _arduino(d,b,root,source,env)
        elif b.backend=="pico":
            obj, version = _pico(d,root,source,env)
        elif b.backend=="pio":
            obj, version = _pio(d,root,source,env)
        else:
            raise ValueError("缺少匹配的板卡构建适配器。")
        for fmt, suffix in (("binary","bin"),("ihex","hex")):
            if obj:_execute([obj,"-O",fmt,"-R",".eeprom","app.elf","app."+suffix],root,env)
        data = (root/"app.bin").read_bytes()
        memory = load_elf(root/"app.elf",data,b)
        margin = {"avr":384,"pico":8192,"pio":98304}[b.backend]
        if memory.used+margin>b.sram:
            raise ValueError(f"静态 RAM {memory.used}/{b.sram} B，需至少留出 {margin} B，"
                             "请缩减缓存、常量表或改选容量更大的主控。")
        if obj:check_hex((root/"app.hex").read_text(encoding="ascii"),data,memory.flash_base)
        names = artifacts(b)
        if b.backend=="pico":
            (root/"app.uf2").write_bytes(uf2(data))
        if input_digest(folder)!=inputs:
            raise ValueError("编译期间工程输入发生变化，请重试。")
        checks = {n:digest((root/n).read_bytes()) for n in names}
        report = dict(board=b.key, target=b.name, tool=b.tool, version=version[:210], cpu=b.cpu,
                      origin=hex(ESP_FILES["app.bin"] if b.backend=="pio" else memory.flash_base), bytes=len(data), ram_static=memory.used, ram_total=b.sram,
                      flash_total=b.flash, files=checks, sha256=checks["app.bin"], at=stamp(),
                      source_sha256=inputs, elf_sha256=checks["app.elf"], seconds=round(time.perf_counter()-start,2))
        with tempfile.TemporaryDirectory(dir=out) as stage:
            staged = Path(stage)
            for name in names:shutil.copyfile(root/name,staged/name)
            (staged/"result.json").write_text(json.dumps(report,ensure_ascii=True,indent=2),encoding="ascii")
            for name in (*names,"result.json"):
                replace_file(staged/name,out/name)
    return (f"{b.name} · {b.tool} 编译通过 · Flash {len(data)}/{b.flash} B · "
            f"静态 RAM {memory.used}/{b.sram} B · SHA-256 {checks['app.bin'][:12]}")


def verified(folder, b, report):
    out = folder/"build"
    names = set(artifacts(b))
    expected = {n:digest((out/n).read_bytes()) for n in names if (out/n).resolve()==out/n}
    return (set(expected)==names and report["board"]==b.key and report["target"]==b.name and
            report["source_sha256"]==input_digest(folder) and report["files"]==expected and
            report["sha256"]==expected["app.bin"] and report["elf_sha256"]==expected["app.elf"] and
            report["origin"]=={"avr":"0x0","pio":"0x10000","pico":"0x10000000"}[b.backend])
