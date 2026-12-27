"""Offline discovery only. No network, shell, project-local packages or arbitrary commands."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re

from .config import available, find_program, tools_home, managed_only
from .targets import BOARDS

ESP_PLATFORM = "9.0.0"
PIO_VERSION = "6.2.0"
SDK_VERSION = "2.3.1"
AVR8JS_VERSION = "0.21.2"
MANAGED = tools_home()
SUFFIX = ".exe" if os.name == "nt" else ""


def _absolute(value, is_file=False):
    p = Path(value).expanduser()
    if p.is_absolute() and (p.is_file() if is_file else p.is_dir()):
        return p.resolve()
    return None


def _program(name, variable, defaults=()):
    if override := os.getenv(variable):
        p = _absolute(override, True)
        return str(p) if p and (not SUFFIX or p.suffix.lower() == SUFFIX) else None
    locations={"cmake":"cmake/bin","ninja":"ninja","node":"node","arduino-cli":"arduino-cli"}
    managed=MANAGED/locations[name]/(name+SUFFIX)
    if managed.is_file():return str(managed)
    if managed_only():return None
    options = [Path(x)/(name+SUFFIX) for x in os.get_exec_path() if Path(x).is_absolute()]
    options.extend(defaults)
    if os.name == "nt" and name in ("cmake", "ninja"):
        root = Path(Path.home().anchor) / "ST"
        options.extend(sorted(root.glob("STM32CubeCLT_*/*/bin/"+name+SUFFIX), reverse=True))
    return next((str(p.resolve()) for p in options if p.is_absolute() and p.is_file()), None)


def _avr():
    local = Path(os.getenv("LOCALAPPDATA", str(Path.home()/"AppData"/"Local")))
    systems = [local / "Programs", *(Path(os.environ[k]) for k in ("ProgramFiles", "ProgramFiles(x86)") if k in os.environ)]
    cli = _program("arduino-cli", "BENCHLAB_ARDUINO_CLI",
                   [MANAGED/("arduino-cli"+SUFFIX), *[f/"Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe" for f in systems]])
    default = local/"Arduino15" if os.name == "nt" else Path.home()/".arduino15"
    if managed_only() or (MANAGED/"arduino-data/packages/arduino/hardware/avr").exists():default=MANAGED/"arduino-data"
    data = _absolute(os.getenv("ARDUINO_DIRECTORIES_DATA", str(default)))
    core = gcc = None
    if data:
        base = data/"packages/arduino"
        def latest(pattern):
            return next(iter(sorted(base.glob(pattern), reverse=True)), None)
        core = latest("hardware/avr/*/platform.txt")
        gcc = latest("tools/avr-gcc/*/bin/avr-objcopy"+SUFFIX)
    package = _absolute(os.getenv("BENCHLAB_AVR8JS", str(MANAGED/"node_modules/avr8js")))
    if package:
        try:
            meta = json.loads((package/"package.json").read_text(encoding="utf8"))
            if (meta["name"] != "avr8js" or meta["version"] != AVR8JS_VERSION or
                    not (package/"dist/cjs/index.js").is_file()):
                package = None
        except (OSError, ValueError, TypeError, KeyError):
            package = None
    return {"Arduino CLI": cli, "arduino:avr": str(core.parent) if core else None,
            "avr-objcopy": str(gcc) if gcc else None, "Node.js": _program("node", "BENCHLAB_NODE"),
            "AVR8js "+AVR8JS_VERSION: str(package) if package else None}


def _arm():
    paths = {}
    for suffix in ("gcc", "objcopy", "nm"):
        name = "arm-none-eabi-" + suffix
        try:
            paths[name] = find_program(name)
        except ValueError:
            paths[name] = None
    paths["Unicorn"] = "Python" if available("unicorn") else None
    return paths


def _platformio():
    cli = MANAGED/"pio-env"/("Scripts" if SUFFIX else "bin")/("pio"+SUFFIX)
    path = _absolute(os.getenv("BENCHLAB_PIO",str(cli)),True)
    if path and SUFFIX and path.suffix.lower()!=SUFFIX:path=None
    base = _absolute(os.getenv("BENCHLAB_PIO_CORE",str(MANAGED/"pio-core")))
    def validate():
        if not base:return None
        try:
            platform = base/"platforms/espressif32"
            if json.loads((platform/"platform.json").read_text(encoding="utf8"))["version"]!=ESP_PLATFORM:
                return None
            if not (platform/"boards/esp32-c3-devkitm-1.json").is_file():return None
            for key, version in (("framework-arduinoespressif32","4.40000.0"),
                  ("framework-arduinoespressif32-esp32c3-libs","4.0.0"),
                  ("toolchain-riscv32-esp","15.2.0+20251204"),("tool-esptool","2.50400.0"),
                  ("tool-scons",None)):
                package = base/"packages"/key
                meta = json.loads((package/"package.json").read_text(encoding="utf8"))
                if meta["name"]!=key or (version and meta["version"]!=version):return None
            return str(base)
        except (OSError,ValueError,KeyError,TypeError):
            return None
    return {"PlatformIO":str(path) if path else None, "Espressif32 "+ESP_PLATFORM:validate(),
            "Unicorn":"Python" if available("unicorn") else None}


def discover(b):
    if b.backend == "pio":
        return _platformio()
    if b.backend == "avr":
        return _avr()
    paths = _arm()
    if b.backend == "pico":
        sdk = _absolute(os.getenv("BENCHLAB_PICO_SDK") or os.getenv("PICO_SDK_PATH") or str(MANAGED/("pico-sdk-"+SDK_VERSION)))
        if sdk and not all((sdk/relative).is_file() for relative in
                           ("pico_sdk_version.cmake", "external/pico_sdk_import.cmake", "pico_sdk_init.cmake")):
            sdk = None
        paths.update({"Pico SDK": str(sdk) if sdk else None, "CMake": _program("cmake", "BENCHLAB_CMAKE"),
                      "Ninja": _program("ninja", "BENCHLAB_NINJA")})
    return paths


def missing(b, paths=None, *, build_only=False):
    deps = discover(b) if paths is None else paths
    return [k for k, v in deps.items() if not v and not (
        build_only and (k in ("Unicorn", "Node.js") or k.startswith("AVR8js")))]


def require(b, *, build_only=False):
    deps = discover(b)
    absent = missing(b, deps, build_only=build_only)
    if absent:
        raise ValueError(f"{b.name} 缺少或未找到 " + "、".join(absent) +
                         "。请在「环境检查 → 主控与工具」按提示补齐，重新检测后继续，原工程保留。")
    return deps


def catalog():
    """Share only availability, never a personal path or attached hardware identity."""
    lines = []
    for b in BOARDS.values():
        absent = missing(b)
        state = "待配置 "+"/".join(absent) if absent else "依赖已发现"
        lines.append(f"{b.key}={b.name} {b.chip} / {b.tool} / {b.volts} / 至多{b.maximum}输入 / "
                     f"最多{len(b.lamps)}灯 / RAM {b.sram//1024} KiB / 板约{b.price[0]}–{b.price[1]}元。{b.fit} "
                     + (f"旋钮 {b.knob} 0–{b.adc_max}，使用时另接 0–{b.digital_limit(pot=True)} 路数字输入。" if b.knob else "") + state+"。")
    return "\n".join(lines)
