"""Install official Arduino ARM and classic AVR cores from the signed index.

Only package metadata and checked upstream archives determine tool names. The
caller supplies the post-policy sketch as strings, never a directory, library
path, flag, board menu, recipe or command. No upload or discovery of devices.
"""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import lru_cache
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile

from .config import tools_home
from .fsops import replace_file, move_new


INDEX = "https://downloads.arduino.cc/packages/package_index.tar.bz2"
CLI_VERSION = "1.2.0"
# Hash of the executable in the hash-pinned Windows release in setup_boards.py.
CLI_SHA = "fbb3ed567eac4d781de28fa7f0c8d4e161fc26448a694fbd09f2dac6b629b1f7"
LIBRARIES = {
    "SD": ("1.3.0", "94b030f2ef4b55658e8505dc3043946878e6dc7644cbdcbf2b51bdea8bebff32"),
    "RTCZero": ("1.6.0", "f072128c65911867531989488ec794f176bb2753f601c536eace282292cc7202"),
}
_INPUT = frozenset({"Main.ino", "bench.cpp", "bench.h", "drivers.h", "app.h"})
_RETRY = "请检查官方源、代理、系统证书或磁盘空间，重试时将复用已校验的包。"
_FQBN = re.compile(r"arduino:([a-z][a-z0-9_]{0,47}):([A-Za-z0-9_][A-Za-z0-9_-]{0,79})")
_VERSION = re.compile(r"\d{1,5}\.\d{1,5}\.\d{1,5}(?:-[a-zA-Z0-9_.-]{1,40})?")


# Cache only the official platform core archive in this process. Sketches,
# libraries and driver files are always compiled afresh in a private job.
_CORES = OrderedDict()
_CORE_LOCK = threading.Lock()


def _core_key(spec, compiler):
    return (compiler, spec["fqbn"], spec["source_sha256"], spec["cli_sha256"],
            tuple(i["sha256"] for i in spec["tools"] + spec["libraries"]))


def _reuse_core(key, job):
    with _CORE_LOCK:
        hit = _CORES.get(key)
    if hit:
        folder, content, timestamp = hit
        dst = job / "r/cores" / folder / "core.a"
        dst.parent.mkdir(parents=True)
        dst.write_bytes(content)
        os.utime(dst, ns=(timestamp, timestamp))
    return bool(hit)


def _retain_core(key, job):
    found = list((job / "b/cores").glob("*/core.a"))
    if len(found) == 1 and 0 < found[0].stat().st_size <= 32 * 1024**2:
        folder = found[0].parent.name
        if re.fullmatch("[a-zA-Z0-9_-]{8,200}", folder):
            with _CORE_LOCK:
                _CORES[key] = (folder, _plain(found[0]).read_bytes(), found[0].stat().st_mtime_ns)
                _CORES.move_to_end(key)
                while len(_CORES) > 3 or sum(len(v[1]) for v in _CORES.values()) > 40 * 1024**2:
                    _CORES.popitem(last=False)


def _sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _plain(p):
    """Disallow reparse-point traversal, including a dangling destination."""
    if (not p.is_absolute() or p == Path(p.anchor) or p.resolve() != p
            or p.is_symlink() or p.is_junction() or ".." in p.parts):
        raise ValueError("请选择可靠的本地普通目录，不能是目录链接、根目录或相对路径。")
    return p


def _short(p):
    # Legacy ARM GCC expands its own relative search paths and can exceed MAX_PATH.
    if sys.platform == "win32":
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, len(buf))
        if 0 < n < len(buf) and Path(buf.value).samefile(p):
            return buf.value
    return str(p)


def _active(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError("已取消。已校验的下载和原工程保留。")


def _validate(fqbn, version, libs):
    if (not isinstance(fqbn, str) or not _FQBN.fullmatch(fqbn)
            or not isinstance(version, str) or (version and not _VERSION.fullmatch(version))):
        raise ValueError("请选择官方索引的完整 arduino:架构:板卡标识和有效的版本号。")
    if fqbn.split(":")[1] == "megaavr":
        raise ValueError("此工具链只接入经典 arduino:avr，megaAVR 需要独立验证。")
    if not isinstance(libs, (tuple, list)) or not all(isinstance(k, str) and k in LIBRARIES for k in libs):
        raise ValueError("仅可选经校验的 Arduino SD、RTCZero 库。")
    if "RTCZero" in libs and fqbn.split(":")[1] != "samd":
        raise ValueError("RTCZero 仅支持兼容的 SAMD 板卡。")


def _env(network):
    # No shell, ambient compiler flags, sketchbook, CLI profiles or inherited paths.
    keep = {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "PATHEXT",
            "LOCALAPPDATA", "APPDATA", "USERPROFILE", "PROGRAMDATA", "COMSPEC"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    win = Path(os.environ["SystemRoot"])
    env["PATH"] = os.pathsep.join((str(win / "System32"), str(win)))
    env["SOURCE_DATE_EPOCH"] = "1704067200"
    env["ARDUINO_UPDATER_ENABLE_NOTIFICATION"] = "false"
    env["ARDUINO_CLOUD_API_SKIP_BOARD_DETECTION_CALLS"] = "true"
    env["ARDUINO_NETWORK_CONNECTION_TIMEOUT"] = "90s"
    if not network:
        # Index update is never run offline. Also block CLI fallback downloads.
        env["ARDUINO_NETWORK_PROXY"] = "http://127.0.0.1:0"
    else:
        proxy = urllib.request.getproxies().get("https", "")
        parsed = urllib.parse.urlsplit(proxy)
        if (parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None
                and parsed.path in ("", "/") and not parsed.query and not parsed.fragment
                and not urllib.request.proxy_bypass("downloads.arduino.cc")):
            env["ARDUINO_NETWORK_PROXY"] = env["HTTPS_PROXY"] = proxy
    return env


def _run(args, cwd, env, cancel, seconds):
    """Capture diagnostics away from the desktop, and limit the child lifetime."""
    _active(cancel)
    deadline = time.monotonic() + seconds
    with tempfile.TemporaryFile(dir=cwd) as stdout, tempfile.TemporaryFile(dir=cwd) as stderr:
        with subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=stdout,
                              stderr=stderr, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
            try:
                while proc.poll() is None:
                    _active(cancel)
                    if time.monotonic() > deadline or stdout.tell() + stderr.tell() > 16 * 1024**2:
                        raise TimeoutError("开发工具超时或输出过长。请检查网络与程序诊断后重试。")
                    time.sleep(0.15)
            finally:
                if proc.poll() is None:
                    try:
                        subprocess.run([Path(os.environ["SystemRoot"]) / "System32/taskkill.exe", "/T",
                                        "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                    if proc.poll() is None:
                        proc.kill()
            stdout.seek(0)
            return proc.returncode, stdout.read(16 * 1024**2)


def _archive(url, digest, target, online, cancel):
    """Publish a file under a CLI-recognized cache name only after verification."""
    _active(cancel)
    _plain(target)
    if target.is_file() and _sha(target) == digest:
        return target
    if not online:
        raise ValueError(f"{target.name} 尚未缓存或校验异常，请允许联网补齐工具后再试。")
    target.parent.mkdir(parents=True, exist_ok=True)
    cache = os.getenv("BENCHLAB_ARCHIVES")
    source = Path(cache) / (digest + ".archive") if cache else None
    with tempfile.TemporaryDirectory(prefix="dl-", dir=target.parent) as tmp:
        part = Path(tmp) / "download"
        if source and source.is_absolute() and source.is_file():
            shutil.copyfile(source, part)
        else:
            curl = Path(os.environ["SystemRoot"]) / "System32/curl.exe"
            args = [curl, "--disable", "--fail", "--silent", "--location", "--proto", "=https",
                    "--proto-redir", "=https", "--max-filesize", "1073741824", "--retry", "1",
                    "--connect-timeout", "30", "--max-time", "600", "--output", part, url]
            status, _ = _run(args, Path(tmp), _env(True), cancel, 1250)
            if status:
                raise ValueError(f"{target.name} 下载失败（curl {status}）。" + _RETRY)
        _active(cancel)
        if _sha(part) != digest:
            raise ValueError(f"{target.name} 的 SHA-256 校验失败，已拒绝该下载。请核对官方发行包或只读缓存。")
        replace_file(part, target)
    return target


def _cli(root, online, cancel):
    # An existing CLI is reusable only if byte-identical to the pinned binary.
    trusted = _plain(root.parent / "arduino-cli/arduino-cli.exe")
    if trusted.is_file() and _sha(trusted) == CLI_SHA:
        return trusted
    exe = _plain(root / "cli/arduino-cli.exe")
    if exe.is_file() and _sha(exe) == CLI_SHA:
        return exe
    from tools.setup_boards import PACKAGES
    url, digest, _, name = PACKAGES["arduino-cli"]
    blob = _archive(url, digest, root / "cli.zip", online, cancel)
    exe.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp, zipfile.ZipFile(blob) as z:
        staged = Path(tmp) / name
        staged.write_bytes(z.read(name))
        if _sha(staged) != CLI_SHA:
            raise ValueError("Arduino CLI 程序与已审核版本不一致。")
        replace_file(staged, exe)
    return exe


def _mcu(props, declared):
    """Prefer CPU flags actually selected by the official compiler recipe."""
    names = [x.split("=", 1)[1].lower() for x in props.get("compiler.cpp.flags", "").split()
             if re.fullmatch("-mcpu=[a-zA-Z0-9+_.-]+", x)]
    return names[-1] if names else props.get("build.mcu") or declared


def _image_sections(props):
    """Use the SDK's actual BIN recipe. HEX and bootloader recipes may differ."""
    recipe = props.get("recipe.objcopy.bin.pattern") or props.get("compiler.elf2hex.bin.flags", "")
    tokens = iter(shlex.split(recipe, posix=False))
    names = []
    for token in tokens:
        if token in ("-j", "--only-section"):
            name = next(tokens, "")
        elif token.startswith("-j"):
            name = token[2:]
        elif token.startswith("--only-section="):
            name = token.split("=", 1)[1]
        else:
            continue
        name = name.strip("\"'")
        if not re.fullmatch(r"\.[a-zA-Z0-9_.-]{1,60}", name):
            raise ValueError("核心的 BIN 转换使用了无法准确核验的目标节选择器。")
        if name not in names:
            names.append(name)
    return names


def _avr_hex(raw, limit):
    """Decode the official application's Intel HEX. No sparse padding or remapping."""
    if not 0 < limit <= 2**24 or len(raw) > min(limit * 16 + 4096, 8 * 1024**2):
        raise ValueError("AVR HEX 长度或应用区上限不合理。")
    fragments = []
    base, eof = 0, False
    for line in raw.splitlines():
        if eof or not re.fullmatch(rb":(?:[0-9a-fA-F]{2}){5,260}", line):
            raise ValueError("AVR HEX 行格式或结束标记错误。")
        record = bytes.fromhex(line[1:].decode("ascii"))
        size, offset, kind = struct.unpack_from(">BHB", record)
        if size != len(record) - 5 or sum(record) % 256:
            raise ValueError("AVR HEX 数据长度或校验和错误。")
        if kind == 0:
            if not size or offset + size > 65536 or base + offset + size > limit:
                raise ValueError("AVR HEX 含有超出应用区或跨段的数据。")
            fragments.append((base + offset, record[4:-1]))
        elif kind in (2, 4) and size == 2 and not offset:
            base = int.from_bytes(record[4:6], "big") << (4 if kind == 2 else 16)
        elif kind == 1 and not size and not offset:
            eof = True
        else:
            raise ValueError("AVR HEX 记录类型或地址不符合标准应用映像。")
    if not eof or not fragments:
        raise ValueError("AVR HEX 缺少应用数据或结束标记。")
    image = bytearray()
    for offset, fragment in sorted(fragments):
        if offset != len(image):
            raise ValueError("AVR HEX 存在重叠、空洞或非零起始地址。")
        image.extend(fragment)
    return bytes(image)


def _verify_avr_elf(raw, image):
    """Independently compare every application byte at its ELF32 load address."""
    if (len(raw) < 52 or raw[:7] != b"\x7fELF\x01\x01\x01"
            or struct.unpack_from("<HHI", raw, 16) != (2, 83, 1)):
        raise ValueError("不是有效的 AVR ELF32 可执行文件。")
    entry, table = struct.unpack_from("<II", raw, 24)
    width, count = struct.unpack_from("<HH", raw, 42)
    if entry or width != 32 or not 1 <= count <= 64 or table < 52 or table + count * width > len(raw):
        raise ValueError("AVR ELF 复位地址或程序头表异常。")
    loads = []
    for index in range(count):
        kind, offset, virtual, addr, size, memory, flags, _ = struct.unpack_from("<8I", raw, table + index * width)
        if kind != 1 or not size:  # Skip non-load headers and RAM-only .bss.
            continue
        if (offset + size > len(raw) or size > memory or addr + size > len(image)
                or (addr == 0 and (virtual or not flags & 1))):
            raise ValueError("AVR ELF 含有无效的应用装载段。")
        loads.append((addr, raw[offset:offset + size]))
    end = 0
    for address, contents in sorted(loads):
        if address != end or image[address:address + len(contents)] != contents:
            raise ValueError("AVR ELF 装载字节与官方应用 HEX 不一致。")
        end += len(contents)
    if not end or end != len(image):
        raise ValueError("AVR ELF 装载长度与官方应用 HEX 不一致。")


def _check_avr_build(spec, props):
    """Assert the default MCU, board and clock selected by the actual CLI."""
    expected = {"build.mcu": spec["mcu"], "build.variant": spec["variant"], "build.board": spec["board_id"],
                "upload.maximum_size": str(spec["flash"])}
    if props.get("upload.maximum_data_size"):
        expected["upload.maximum_data_size"] = str(spec["ram"])
    if any(props.get(k) != v for k, v in expected.items()) or _clock(props) != spec["clock_hz"]:
        raise ValueError("实际 AVR 板卡、默认 CPU、时钟或内存与已审核的板卡配置不一致。")
    for key in ("recipe.c.o.pattern", "recipe.cpp.o.pattern", "recipe.c.combine.pattern"):
        command = props.get(key, "")
        if re.findall(r"(?:^|\s)-mmcu=([^\s]+)", command) != [spec["mcu"]]:
            raise ValueError("AVR 编译或链接命令与已审核的默认 CPU 不一致。")
        if key.endswith(".o.pattern") and re.findall(r"(?:^|\s)-DF_CPU=([^\s]+)", command) != [props["build.f_cpu"]]:
            raise ValueError("AVR 编译频率与官方板卡配置不一致。")


def _diagnostic(result):
    rows = result.get("builder_result", {}).get("diagnostics", [])
    errors = []
    for row in rows:
        if row.get("severity", "").upper() in ("FATAL", "ERROR"):
            label = Path(row.get("file", "")).name
            errors.append(f"{label}:{row.get('line', '')} {row.get('message', '')}")
    if not errors:
        errors = (result.get("compiler_err") or result.get("error") or "请检查工具和目标板配置。").splitlines()[-8:]
    message = "\n".join(errors[:6])
    message = re.sub(r"(?i)\b[a-z]:[\\/][^\r\n]*?[\\/]([^/\\\r\n]*)(?=\r?\n|$)", r"…/\1", message)
    return message[:1200]


def _source(item):
    """Accept only SHA-256-pinned packages on Arduino's own distribution host."""
    url = item["url"].replace("http://downloads.arduino.cc/", "https://downloads.arduino.cc/")
    sha = item["checksum"].removeprefix("SHA-256:")
    file = item["archiveFileName"]
    if (not re.fullmatch(r"https://downloads\.arduino\.cc/[a-zA-Z0-9_./+~-]+", url)
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]{0,170}", file)
            or not item["checksum"].startswith("SHA-256:") or not re.fullmatch("[0-9a-f]{64}", sha)
            or ".." in url or ".." in file or Path(file).is_reserved() or not 0 < int(item["size"]) <= 1024**3):
        raise ValueError("该核心或依赖不符合官方来源、文件名和 SHA-256 校验条件。")
    return {"url": url, "sha256": sha, "file": file}


def _compiler_name(arch):
    return "avr-gcc" if arch == "avr" else "arm-none-eabi-gcc"


def _platforms(pkg):
    for row in pkg["platforms"]:
        arch = row["architecture"]
        if (arch != "megaavr" and not row.get("deprecated") and re.fullmatch(r"[a-z][a-z0-9_]{0,47}", arch)
                and _VERSION.fullmatch(row["version"])
                and any(x["name"] == _compiler_name(arch) for x in row["toolsDependencies"])
                and all(x["packager"] == "arduino" for x in row["toolsDependencies"])):
            yield row


def _toolchain(pkg, platform):
    for spec in platform["toolsDependencies"]:
        dep = next((x for x in pkg["tools"] if x["name"] == spec["name"] and x["version"] == spec["version"]), None)
        host = next((x for kind in ("x86_64-mingw32", "i686-mingw32")
                     for x in (dep or {}).get("systems", []) if x["host"] == kind), None)
        if host is None:
            raise ValueError(f"索引中没有 {spec['name']} 对应的 Windows 工具。")
        yield dict(name=spec["name"], version=spec["version"], **_source(host))


def _library(key):
    ver, sha = LIBRARIES[key]
    file = f"{key}-{ver}.zip"
    return dict(name=key, version=ver, file=file, sha256=sha,
                url="https://downloads.arduino.cc/libraries/github.com/arduino-libraries/" + file)


@lru_cache(maxsize=32)
def _metadata(blob, sha):
    """Read only root package metadata. No installer or sketch code is imported."""
    fields = {}
    names = re.compile(r"(?:[^/]+/)?((?:boards|platform)\.txt|variants/[a-zA-Z0-9_./+-]+(?:\.ld|/(?:variant|pins_arduino)\.h))")

    def key(name):
        match = names.fullmatch(name)
        if not match or ".." in name or "//" in name:
            return None
        if len(fields) > 1024 or match[1] in fields:
            raise ValueError("核心归档重复声明平台文件或链接脚本过多。")
        return match[1]
    if zipfile.is_zipfile(blob):
        with zipfile.ZipFile(blob) as z:
            for i in z.infolist():
                k = key(i.filename)
                if k and i.file_size <= 2**20:
                    fields[k] = z.read(i)
    else:
        with tarfile.open(blob, "r:*") as tar:
            for i in tar:
                k = key(i.name)
                if k and i.isfile() and i.size <= 2**20:
                    fields[k] = tar.extractfile(i).read()
    if not {"boards.txt", "platform.txt"} <= fields.keys():
        raise ValueError("官方核心归档缺少可核验的 boards.txt 或 platform.txt。")
    return fields


def _limits(script):
    """Read direct lengths, never evaluate an expression from a linker script."""
    literal = r"(0x[\da-f]+|\d+[km]?)"
    def size(value):
        if not value:
            return 0
        last = value[-1].lower()
        if last in "km":
            return int(value[:-1]) * (1024 if last == "k" else 1024**2)
        return int(value, 16 if value.lower().startswith("0x") else 10)
    pattern = (r"^\s*(ram|rom|flash)\s*(?:\([^)]*\))?\s*:\s*origin\s*=[^,\n]+,\s*length\s*=\s*"
               + literal + r"\s*(?:-\s*" + literal + r")?\s*$")
    text = re.sub(r"/\*.*?\*/", "", script.decode("latin1"), flags=re.S)
    return {name.lower(): size(n) - size(reserved)
            for name, n, reserved in re.findall(pattern, text, re.I | re.M) if size(n) > size(reserved)}


def _clock(props):
    match = re.fullmatch(r"([0-9]{1,9})(?:[lu]|ul|lu)?", props.get("build.f_cpu", ""), re.I)
    return int(match[1]) if match else 0


def _avr_defaults(props):
    # Arduino CLI selects the first declared value of each board menu. Keep
    # the input identifier free of options and check the effective MCU at build.
    choices = {}
    for key in props:
        match = re.fullmatch(r"menu\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)", key)
        if match:
            choices.setdefault(match[1], match[2])
    resolved = props.copy()
    for menu, value in choices.items():
        prefix = f"menu.{menu}.{value}."
        resolved.update((k[len(prefix):], v) for k, v in props.items() if k.startswith(prefix))
    return resolved, choices


def _boards(data, platform, files=None):
    values = {}
    for line in data.decode("utf-8-sig").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith(("#", "!")):
            values[key.strip()] = value.strip()
    arch = platform["architecture"]
    for key, name in values.items():
        if not re.fullmatch(r"[a-zA-Z0-9_-]+\.name", key):
            continue
        board = key[:-5]
        fqbn = f"arduino:{arch}:{board}"
        if not _FQBN.fullmatch(fqbn) or values.get(board + ".hide", "").lower() == "true":
            continue
        prefix = board + "."
        props = {k[len(prefix):]: v for k, v in values.items() if k.startswith(prefix)}
        extra = {}
        if arch == "avr":
            props, choices = _avr_defaults(props)
            extra = {"menu_defaults": choices, "clock_hz": _clock(props), "board_id": props.get("build.board", "")}

        def number(suffix):
            v = props.get("upload." + suffix, "")
            return int(v) if re.fullmatch("[0-9]{1,10}", v) else 0
        chip = re.search(r"-D__([A-Z][A-Z0-9]*\d[A-Z0-9]*)__", props.get("build.extra_flags", ""))
        variant = props.get("build.variant", "")
        relative = "variants/" + variant + "/" + props.get("build.ldscript", "")
        script = (files or {}).get(relative, b"")
        limit = _limits(script)
        rom = limit.get("flash", limit.get("rom", 0))
        flash = number("maximum_size") or rom
        mcu = props.get("build.mcu", "")
        yield dict(fqbn=fqbn, name=name, core="arduino:" + arch, version=platform["version"],
                   chip=mcu if arch == "avr" else (chip[1] if chip else ""), mcu=mcu, variant=variant, **extra,
                   ram=number("maximum_data_size") or limit.get("ram", 0), flash=flash,
                   app_flash_limit=min(rom, flash) if rom else flash, linker=relative if script else "")


def _fold(value):
    return re.sub("[^a-z0-9]", "", value.casefold().replace("arduino", ""))


def _search_term(query):
    # Arduino board packages generally drop Microchip's AT prefix from
    # SAM compiler defines. Preserve unrelated chip and board identifiers.
    term = _fold(query)
    return term[2:] if re.match(r"atsam[a-z]?\d", term) else term


def _matches_board(row, query):
    if _FQBN.fullmatch(query):
        return row["fqbn"].casefold() == query.casefold()
    phrase = _search_term(query)
    if phrase in _fold(row["name"]):
        return True
    if row["core"] == "arduino:avr":
        # A family fragment inside the chip name must not swamp board hits.
        return (_fold(row["fqbn"].rsplit(":", 1)[1]).startswith(phrase)
                or _fold(row["mcu"]).startswith(phrase))
    return any(phrase in _search_term(row[key]) for key in ("fqbn", "chip", "mcu"))


def _rank(p):
    version = p["version"]
    return tuple(map(int, version.split("-")[0].split("."))), "-" not in version


def _find_platforms(pkg, query, installed=()):
    exact = _FQBN.fullmatch(query)
    latest = {}
    for p in _platforms(pkg):
        arch = p["architecture"]
        key = (arch, p["version"]) in installed, _rank(p)
        if arch not in latest or key > latest[arch][0]:
            latest[arch] = key, p
    selected = exact[1] if exact else query.removeprefix("arduino:").lower()
    broad = not query or query.lower() in ("arduino", "all", "arm", "*")
    phrase = _search_term(query)
    for arch, (_, p) in latest.items():
        if query.lower() == "arm" and arch == "avr":
            continue
        all_boards = selected == arch and not exact
        if selected in latest or exact:
            if selected != arch:
                continue
        elif not broad and (not phrase or not (
                phrase in _fold(arch) or phrase in _fold(p["name"])
                or (arch == "avr" and phrase.startswith(("atmega", "attiny")))
                or re.match(re.escape(_fold(arch)) + r"\d", phrase)
                or any(phrase in _fold(b["name"]) or phrase.startswith(_fold(b["name"])) for b in p["boards"]))):
            continue
        yield p, broad, all_boards or (phrase in _fold(p["name"]) and not exact)


class _Depot:
    def __init__(self, root, online, notify, cancel):
        self.root, self.online = root, online
        self.cancel, self.notify = cancel, notify
        self.data = _plain(root / "data")
        self.cache = _plain(root / "cache")
        self.staging = _plain(root / "downloads")
        self.archives = _plain(self.staging / "packages")
        self.cli = _cli(root, online, cancel)
        self.package, self.index_sha = self._read_index()
        self.capacities = {}

    def _cpp_headers(self, compiler, props, cwd):
        # Some legacy GCC releases combine -iprefix with long, unnormalised
        # relative paths on Windows. Ask that same compiler for its selected
        # multilib. Never substitute a different ABI's headers or toolchain.
        flags = next((s.split("=", 1)[1] for s in props if s.startswith("compiler.cpp.flags=")), "")
        selected = [s for s in flags.split() if re.fullmatch(
            r"-m(?:thumb|arm|(?:cpu|arch|fpu|float-abi)=[a-zA-Z0-9_+.-]+)", s)]
        if not selected:
            return None
        gpp = compiler / "arm-none-eabi-g++.exe"
        rc, raw = _run([gpp, *selected, "-print-multi-directory"], cwd, _env(False), self.cancel, 30)
        directory = raw.decode("ascii", "ignore").strip()
        if rc or not re.fullmatch(r"[A-Za-z0-9+_/-]+", directory) or directory.startswith("/"):
            return None
        root = compiler.parent / "arm-none-eabi/include/c++"
        candidates = [p / "arm-none-eabi" / directory for p in root.iterdir() if p.is_dir()]
        if len(candidates) == 1 and (_plain(candidates[0]) / "bits/c++config.h").is_file():
            return _short(candidates[0])
        return None

    def _invoke(self, args, *, network=False, seconds=300, log=None, compiler=None, job=None):
        with tempfile.TemporaryDirectory(prefix="cfg-", dir=self.root) as td:
            tmp = Path(td)
            cfg = tmp / "cli.yaml"
            options = {"build_cache": {"extra_paths": [str(job / "r")]}} if job else {}
            cfg.write_text(json.dumps(options), encoding="ascii")
            env = _env(network)
            env.update(ARDUINO_DIRECTORIES_DATA=str(self.data), ARDUINO_DIRECTORIES_USER=str(tmp / "user"),
                       ARDUINO_DIRECTORIES_DOWNLOADS=str(self.staging), ARDUINO_BUILD_CACHE_PATH=str(job / "b" if job else self.cache))
            config = [self.cli, "--no-color", "--json", "--config-file", cfg]
            if log:
                config += ["--log-format", "json", "--log-level", "info", "--log-file", log]
            def invoke():
                status, output = _run(config + args, tmp, env, self.cancel, seconds)
                try:
                    return status, json.loads(output) if output.strip() else {}
                except (ValueError, UnicodeError):
                    raise ValueError("开发工具未返回完整 JSON，请检查磁盘或输出长度。") from None

            code, report = invoke()
            if compiler and code and re.search(r"bits/(?:c\+\+config|os_defines|cpu_defines)\.h: No such file",
                                               report.get("compiler_err", "")):
                headers = self._cpp_headers(compiler, report.get("builder_result", {}).get("build_properties", []), tmp)
                if headers:
                    self.notify("已定位 Windows 长路径问题，按当前 GCC 的实际指令集重新定位标准头文件")
                    env["CPLUS_INCLUDE_PATH"] = headers
                    code, report = invoke()
                if code and re.search(r"bits/.+\.h: No such file", report.get("compiler_err", "")):
                    raise ValueError("GCC 的 Windows 头文件路径仍过长。请使用短的本地 BENCHLAB_TOOLS 目录后重试。")
            if compiler and job and code and re.search(
                    r"\bcore\.a['\"]?:\s*(?:Permission denied|Access is denied|拒绝访问)",
                    report.get("compiler_err") or report.get("error") or "", re.I):
                # Windows can briefly hold the archive while GNU ar replaces it.
                # Never use the partial archive for this build or a future one.
                self.notify("Windows 暂时占用了核心库，换用独立短路径重新构建一次")
                cfg.write_text("{}\n", encoding="ascii")
                env["ARDUINO_BUILD_CACHE_PATH"] = str(job / "retry")
                args = [*args[:-1], "--build-path", job / "fresh", args[-1]]
                if "--jobs" in args:
                    args[args.index("--jobs") + 1] = "2"
                code, report = invoke()
            if code or report.get("success") is False:
                if args[0] == "compile":
                    raise ValueError("交叉编译未通过，请检查代码与依赖。\n" + _diagnostic(report))
                raise ValueError(f"Arduino CLI {' '.join(args[:2])} 失败（{code}）。" + _RETRY)
            return report

    def _read_index(self):
        path = _plain(self.data / "package_index.json")
        sig = _plain(self.data / "package_index.json.sig")
        required = (path, sig, self.data / "library_index.json", self.data / "library_index.json.sig")
        ready = all(_plain(x).is_file() for x in required)
        marker = _plain(self.root / "index.checked")
        stale = not marker.is_file() or time.time() - marker.stat().st_mtime > 86400
        refreshed = False
        if not ready and not self.online:
            raise ValueError("尚无完整的官方板卡索引，请允许联网初始化。")
        if self.online and (not ready or stale):
            self.notify("通过独立 Arduino CLI 获取官方签名索引与基础工具")
            try:
                self._invoke(["core", "update-index"], network=True, seconds=600)
                refreshed = True
            except (ValueError, TimeoutError):
                if not ready:
                    raise
                self.notify("本次更新未完成，尝试重新验证本机保留的签名索引")
        if not (path.is_file() and sig.is_file()):
            raise ValueError("未收到 Arduino 官方索引签名，请检查网络后重试。")
        raw = path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        # The pinned CLI checks Arduino's detached signature with its embedded
        # trust store. Do not treat an index that merely parses as authenticated.
        with tempfile.TemporaryDirectory(dir=self.root) as td:
            log = Path(td) / "receipt.jsonl"
            self._invoke(["core", "list"], log=log, seconds=120)
            receipts = [json.loads(s) for s in log.read_text("utf8").splitlines()] if log.is_file() else []
        signed = any(ev.get("msg") == "Checking signature" and ev.get("trusted") is True
                     and Path(ev.get("index", "")) == path and Path(ev.get("signatureFile", "")) == sig
                     for ev in receipts)
        if not signed or _sha(path) != sha:
            raise ValueError("Arduino 官方索引签名未通过或内容已变更，拒绝安装。请换用干净的工具目录再初始化。")
        pkg = next((p for p in json.loads(raw)["packages"] if p["name"] == "arduino"), None)
        if not pkg:
            raise ValueError("官方索引缺少 Arduino 发布者。")
        if refreshed:
            marker.touch()
        return pkg, sha

    def _get(self, item):
        return _archive(item["url"], item["sha256"], self.archives / item["file"], self.online, self.cancel)

    def _records(self, p):
        ref = _source(p)
        blob = self._get(ref)
        info = _metadata(blob, ref["sha256"])
        return list(_boards(info["boards.txt"], p, info)), info

    def _hardware(self, p):
        return _plain(self.data / "packages/arduino/hardware" / p["architecture"] / p["version"])

    def _installed(self, p, info):
        directory = self._hardware(p)
        if not directory.exists():
            return False
        receipt = _plain(directory / "installed.json")
        packages = json.loads(receipt.read_bytes())["packages"] if receipt.is_file() else []
        bound = any(q["name"] == "arduino" and any(
            hw["architecture"] == p["architecture"] and hw["version"] == p["version"]
            and hw["checksum"] == p["checksum"] for hw in q["platforms"]) for q in packages)
        if (not bound or not all(_plain(directory / f).is_file() and _sha(directory / f) == hashlib.sha256(b).hexdigest()
                    for f, b in info.items())
                or any((directory / f).exists() for f in ("boards.local.txt", "platform.local.txt"))):
            raise ValueError("核心平台定义已变更或不完整。请保留旧工具目录，用新的独立目录重新安装。")
        return True

    def search(self, query):
        results = []
        folder = _plain(self.data / "packages/arduino/hardware")
        keep = {(v.parent.name, v.name) for v in folder.glob("*/*") if v.is_dir()}
        for p, broad, all_boards in _find_platforms(self.package, query, keep):
            _active(self.cancel)
            try:
                ref = _source(p)
                # A valid board definition alone does not establish Windows
                # support. Future releases must also have trusted dependencies.
                tools = list(_toolchain(self.package, p))
            except ValueError:
                if broad:
                    continue
                raise
            core = "arduino:" + p["architecture"]
            if (broad or not self.online) and not (self.archives / ref["file"]).is_file():
                results.append(dict(name=p["name"], core=core, version=p["version"], fqbn="",
                                    installed=False, support="index_only", boards=[b["name"] for b in p["boards"]],
                                    source=ref["url"], source_sha256=ref["sha256"]))
                continue
            rows, info = self._records(p)
            installed = self._installed(p, info)
            for row in rows:
                if broad or all_boards or _matches_board(row, query):
                    if installed and p["architecture"] == "avr" and not row["ram"]:
                        row = self._avr_capacity(row, self.compiler_dir(tools, "avr"))
                    results.append(dict(row, installed=installed, support="installed" if installed else "available",
                                        source=ref["url"], source_sha256=ref["sha256"]))
        return results

    def _install(self, p, info, tools):
        arch, version = p["architecture"], p["version"]
        directory = self._hardware(p)
        if self._installed(p, info):
            return
        if not self.online:
            raise ValueError(f"尚未安装 arduino:{arch}@{version}，请允许联网补齐后继续。")
        if directory.parent.is_dir() and any(directory.parent.iterdir()):
            raise ValueError("该架构的其它版本已安装。请选已装版本或另设 BENCHLAB_TOOLS 目录，旧版本将保留。")
        self.notify(f"校验并下载 arduino:{arch}@{version} 的 {len(tools)} 个官方依赖")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self._get, tools))
        _active(self.cancel)
        self.notify("从已校验的归档安装平台，跳过安装脚本与设备驱动")
        self._invoke(["core", "install", f"arduino:{arch}@{version}",
                      "--skip-post-install", "--skip-pre-uninstall", "--no-overwrite"], seconds=1200)
        if not self._installed(p, info):
            raise ValueError("板卡核心安装结果不完整。请检查磁盘空间后重试。")

    def ensure(self, fqbn, version, libs):
        arch = fqbn.split(":")[1]
        choices = [p for p in _platforms(self.package) if p["architecture"] == arch
                   and (not version or p["version"] == version)]
        if not choices:
            raise ValueError("未找到该版本的 Arduino 官方 ARM 或经典 AVR 工具链，请检查架构、版本和索引。")
        # Keep a working pinned core even if the online index has advanced.
        # An explicit new version never silently replaces a previous installation.
        p = max(choices, key=lambda row: (self._hardware(row).is_dir(), _rank(row)))
        ref = _source(p)
        rows, info = self._records(p)
        row = next((x for x in rows if x["fqbn"] == fqbn), None)
        if not row:
            raise ValueError("官方核心的 boards.txt 不包含该 FQBN，请用发现结果中的完整标识，注意大小写。")
        tools = list(_toolchain(self.package, p))
        libraries = [_library(key) for key in sorted(set(libs))]
        self._install(p, info, tools)
        for lib in libraries:
            self.notify(f"核验官方库 {lib['name']} {lib['version']}")
            self._get(lib)
        compiler = self.compiler_dir(tools, arch)
        if arch == "avr":
            row = self._avr_capacity(row, compiler)
        headers = {name: hashlib.sha256(data).hexdigest() for name, data in info.items()
                   if name in {f"variants/{row['variant']}/{n}" for n in ("variant.h", "pins_arduino.h")}}
        return dict(row, installed=True, support="installed", tools=tools, libraries=libraries, pin_headers=headers,
                    source=ref["url"], source_sha256=ref["sha256"], index=INDEX,
                    index_sha256=self.index_sha, index_verified=True, cli=CLI_VERSION, cli_sha256=CLI_SHA)

    def _avr_capacity(self, row, compiler):
        # Some official boards omit upload.maximum_data_size. Obtain constants
        # from this toolchain's MCU header without parsing C or running code.
        mcu = row["mcu"]
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,39}", mcu) or not row["clock_hz"]:
            raise ValueError("AVR 默认 CPU 或工作频率不完整。")
        key = (compiler, mcu)
        if key not in self.capacities:
            with tempfile.TemporaryDirectory(dir=self.root) as td:
                job = Path(td)
                source, obj, output = job / "limits.c", job / "limits.o", job / "limits.bin"
                source.write_text(
                    '#include <avr/io.h>\n'
                    'const unsigned long limits[] __attribute__((section(".bl_limits"), used)) = {\n'
                    ' RAMSTART, (unsigned long)RAMEND + 1UL - RAMSTART, (unsigned long)FLASHEND + 1UL };\n',
                    encoding="ascii")
                commands = ([compiler / "avr-gcc.exe", "-mmcu=" + mcu, "-c", source, "-o", obj],
                            [compiler / "avr-objcopy.exe", "-O", "binary", "-j", ".bl_limits", obj, output])
                if (any(_run(cmd, job, _env(False), self.cancel, 30)[0] for cmd in commands)
                        or not output.is_file() or output.stat().st_size != 12):
                    raise ValueError("无法从官方 AVR 芯片头文件核验存储容量。")
                self.capacities[key] = struct.unpack("<III", output.read_bytes())
        start, ram, flash = self.capacities[key]
        if not (0 < (row["ram"] or ram) <= ram <= 65536 - start and 0 < row["flash"] <= flash <= 2**24):
            raise ValueError("AVR 板卡的应用容量超出实际芯片范围。")
        return dict(row, ram=row["ram"] or ram, ram_start=start, physical_ram=ram, physical_flash=flash)

    def compiler_dir(self, tools, arch):
        name = _compiler_name(arch)
        gcc = next(x for x in tools if x["name"] == name)
        folder = _plain(self.data / "packages/arduino/tools" / name / gcc["version"] / "bin")
        prefix = name.removesuffix("gcc")
        if not all(_plain(folder / (prefix + command + ".exe")).is_file()
                   for command in ("gcc", "g++", "objcopy")):
            raise ValueError(f"专用工具目录中的 {name} 不完整。请保留旧工具目录，在干净目录重新安装。")
        return folder

    def build(self, spec, files, dest):
        from tools.setup_boards import unpack
        arch = spec["core"].split(":")[1]
        compiler = self.compiler_dir(spec["tools"], arch)
        self.notify(f"交叉编译 {spec['name']} · {spec['core']} {spec['version']}")
        with tempfile.TemporaryDirectory(dir=self.root, prefix="job-") as tmp:
            job = Path(tmp)
            sketch = job / "Main"
            sketch.mkdir()
            for name, source in files.items():
                (sketch / name).write_bytes(source.encode("utf8"))
            args = ["compile", "--fqbn", spec["fqbn"], "--build-property",
                    "compiler.path=" + _short(compiler) + "/", "--jobs", "5"]
            key = _core_key(spec, compiler)
            if _reuse_core(key, job):
                self.notify("找到同一工具链已编译的核心库，重新编译本项目代码")
            for lib in spec["libraries"]:
                directory = job / lib["name"]
                unpack(self.archives / lib["file"], directory)
                extracted = directory / f"{lib['name']}-{lib['version']}"
                if not (extracted / "library.properties").is_file():
                    raise ValueError("库目录与上游版本不符。")
                args += ["--library", extracted]
            reply = self._invoke(args + [sketch], seconds=600, compiler=compiler, job=job)
            _active(self.cancel)
            build_info = reply["builder_result"]
            build = _plain(Path(build_info["build_path"]))
            if build != job / "fresh" and not build.is_relative_to(job / "b/sketches"):
                raise ValueError("板级工具在独立构建目录外创建了产物，已停止读取。")
            platform = build_info["board_platform"]
            props = dict(k.split("=", 1) for k in build_info["build_properties"] if "=" in k)
            core_id = spec["core"]
            installed = self._hardware(dict(architecture=core_id.split(":")[1], version=spec["version"]))
            if (reply.get("success") is not True or props.get("build.fqbn") != spec["fqbn"]
                    or platform["id"] != core_id or platform["version"] != spec["version"]
                    or Path(platform["install_dir"]).resolve() != installed):
                raise ValueError("实际编译目标或核心路径与选型不一致。")
            selected = []
            for item in build_info.get("used_libraries", []):
                location = Path(item["install_dir"]).resolve()
                if not (location.is_relative_to(installed / "libraries") or location.is_relative_to(job)):
                    raise ValueError("检测到不属于本次 SDK 的外部库，请使用干净的独立工具目录。")
                selected.append(dict(name=item["name"], version=item.get("version", "")))
            avr = arch == "avr"
            elf = _plain(build / "Main.ino.elf")
            image = _plain(build / ("Main.ino.hex" if avr else "Main.ino.bin"))
            if not (elf.is_file() and image.is_file() and elf.stat().st_size and image.stat().st_size):
                raise ValueError(f"当前板的官方构建未同时生成 ELF 和 {'HEX' if avr else 'BIN'}，不能用于软件回放。")
            sections = {s["name"]: s["size"] for s in build_info.get("executable_sections_size", [])}
            flash = int(props.get("upload.maximum_size") or spec["flash"])
            ram = int(props.get("upload.maximum_data_size") or spec["ram"])
            budget = min(flash, spec["app_flash_limit"] or flash)
            metadata = {}
            if avr:
                _check_avr_build(spec, props)
                # Only the application HEX. Ignore .eep and .with_bootloader.*.
                source = image.read_bytes()
                binary = _avr_hex(source, budget)
                if sections.get("text") != len(binary):
                    raise ValueError("AVR HEX 与编译器报告的应用大小不一致。")
                image_sections = [".text", ".data"]
                metadata = dict(source_format="intel_hex", image_format="bin", image_origin=0,
                                hex_sha256=hashlib.sha256(source).hexdigest())
            else:
                image_sections = _image_sections(props)
                binary = image.read_bytes() if image.stat().st_size <= budget else b""
            if not (flash and ram and 0 < len(binary) <= budget and sections.get("data", 0) <= ram):
                raise ValueError("镜像或静态数据超出板卡资源，或核心未提供可核验的容量。")
            # Keep the normal symbol table for CPU checks, remove compiler debug paths.
            clean = job / "firmware.elf"
            objcopy = "avr-objcopy.exe" if avr else "arm-none-eabi-objcopy.exe"
            remove = ["-R", ".eeprom"] if avr else []
            code, _ = _run([compiler / objcopy, "--strip-debug", *remove, elf, clean],
                           job, _env(False), self.cancel, 60)
            raw = clean.read_bytes() if not code and clean.is_file() else b""
            if not raw.startswith(b"\x7fELF\x01\x01"):
                raise ValueError("ELF 文件未通过检查。")
            if avr:
                _verify_avr_elf(raw, binary)
            blobs = {"firmware.elf": raw, "firmware.bin": binary}
            _active(self.cancel)
            if build != job / "fresh":
                _retain_core(key, job)
            _publish(dest, blobs)
            return dict(spec, ram=ram, flash=flash, ram_used=sections.get("data"), mcu=_mcu(props, spec["mcu"]),
                        flash_used=len(binary), used_libraries=selected, elf="firmware.elf", **metadata,
                        image="firmware.bin", image_sections=image_sections, image_sha256=hashlib.sha256(blobs["firmware.bin"]).hexdigest(),
                        elf_sha256=hashlib.sha256(blobs["firmware.elf"]).hexdigest())


def _publish(dest, blobs):
    """Install only the two fixed outputs. Keep a previous pair on a failed commit."""
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest, prefix=".stage-") as td:
        tmp = Path(td)
        for name, data in blobs.items():
            target = _plain(dest / name)
            if target.exists():
                if not target.is_file():
                    raise ValueError("固件目录中存在同名的非普通文件。")
                shutil.copyfile(target, tmp / (name + ".old"))
            (tmp / name).write_bytes(data)
        committed = []
        try:
            for name in blobs:
                replace_file(tmp / name, dest / name)
                committed.append(name)
        except OSError:
            for name in committed:
                old = tmp / (name + ".old")
                if old.is_file():
                    replace_file(old, dest / name)
                else:
                    move_new(dest / name, tmp / name)
            raise


@contextmanager
def _session(online, notify, cancel):
    _active(cancel)
    if type(online) is not bool:
        raise ValueError("请选择是否允许联网。")
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        raise ValueError("官方 Arduino 工具适配目前仅验证 Windows x64。")
    import msvcrt
    root = _plain(_plain(tools_home()) / "forge")
    if not online and not root.is_dir():
        raise ValueError("尚未安装开发工具，请允许联网补齐后继续。")
    root.mkdir(parents=True, exist_ok=True)
    with _plain(root / "sdk.lock").open("a+b") as lock:
        deadline = time.monotonic() + 1260
        waiting = False
        while True:
            _active(cancel)
            try:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise ValueError("无法取得独立开发工具锁，请检查目录写权限。") from None
                if not waiting:
                    notify("等待另一项 SDK 校验、安装或编译完成…")
                    waiting = True
                if time.monotonic() >= deadline:
                    raise ValueError("另一项工具安装或编译尚未结束，请稍后继续。") from None
                time.sleep(.2)
        try:
            yield _Depot(root, online, notify, cancel)
        except (InterruptedError, TimeoutError):
            raise
        except (OSError, tarfile.TarError, zipfile.BadZipFile, KeyError, json.JSONDecodeError) as exc:
            raise ValueError("工具读写失败或文件不完整，请检查安装目录、磁盘和网络。"
                             f"（{type(exc).__name__}）") from None


def pin_headers(meta):
    """Use only installed headers whose digests match the selected signed board package."""
    if not meta.get("pin_headers"):
        return {}
    _validate(meta["fqbn"], meta["version"], ())
    arch = meta["fqbn"].split(":")[1]
    base = _plain(tools_home() / "forge/data/packages/arduino/hardware" / arch / meta["version"])
    variant = meta["variant"]
    if not re.fullmatch(r"[a-zA-Z0-9_+-]+(?:/[a-zA-Z0-9_+-]+)*", variant):
        raise ValueError("板卡变体目录无效。")
    docs = {}
    for name, expected in meta["pin_headers"].items():
        if name not in {f"variants/{variant}/{n}" for n in ("variant.h", "pins_arduino.h")}:
            raise ValueError("引脚定义文件名不符合已选板型。")
        src = _plain(base / name)
        if not src.is_file() or src.stat().st_size > 2**20:
            raise ValueError("板卡引脚定义文件缺失或过大。")
        data = src.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("已安装引脚定义与官方归档不符，请在干净目录重新安装。")
        docs["SDK-"+expected[:12]] = dict(title=name, url=meta["source"], text=data.decode("utf-8-sig", "replace"))
    return docs


def discover(query: str, *, online=True, notify=print, cancel=None) -> list[dict]:
    """Look up board IDs from official core archives, including before installation.

    Empty queries list platforms without fetching every archive. Use a board name,
    core ID or architecture from these results to request exact board identifiers.
    """
    if not isinstance(query, str) or len(query) > 160:
        raise ValueError("请按公开的板型、FQBN 或架构搜索。")
    if not online and not (tools_home() / "forge/data/package_index.json").is_file():
        return []
    with _session(online, notify, cancel) as depot:
        return depot.search(query.strip())


def ensure(fqbn: str, version: str = "", *, online=True, notify=print, cancel=None, libs=()) -> dict:
    """Resolve a board, verify payloads and install dependencies when authorized."""
    _validate(fqbn, version, libs)
    with _session(online, notify, cancel) as depot:
        return depot.ensure(fqbn, version, libs)


def compile_firmware(fqbn: str, files: dict[str, str], out: Path, *, version: str = "",
                     online=False, notify=print, cancel=None, libs=()) -> dict:
    """Compile a policy-checked sketch and return a portable tool/firmware receipt."""
    _validate(fqbn, version, libs)
    if (not isinstance(files, dict) or "Main.ino" not in files or not set(files) <= _INPUT
            or not all(isinstance(text, str) and "\x00" not in text and len(text) <= 500000 for text in files.values())):
        raise ValueError("只能编译 Main.ino 及受支持的固定源文件，不能传入路径或工程参数。")
    dest = _plain(Path(out).absolute())
    if dest.is_relative_to(tools_home()):
        raise ValueError("请选择工具目录以外的构建输出位置。")
    with _session(online, notify, cancel) as depot:
        spec = depot.ensure(fqbn, version, libs)
        return depot.build(spec, files, dest)
