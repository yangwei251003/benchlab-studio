"""Read-only application files, private workspace and external tool discovery."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from .fsops import move_new
import shutil
import sys
import tempfile


BASE = Path(__file__).resolve().parents[1]


def home_path() -> Path:
    custom = os.environ.get("BENCHLAB_HOME")
    if custom:
        return Path(custom).expanduser().resolve()
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
    return (local / "BenchLab Studio").resolve()


HOME = home_path()
PYTHON = Path(sys.executable).with_name("python.exe") if os.name == "nt" else Path(sys.executable)


def available(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ValueError, ImportError, AttributeError):
        return False


def install_hint(feature, package):
    profile="core" if package=="pypdf" else "full"
    return f"{feature}需要 {package}。请运行 install.cmd {profile}，完成后重新打开工作台。当前项目已保留。"


def ensure_home(home=HOME):
    if home == BASE or home.is_relative_to(BASE / "projects"):
        raise ValueError("请选择源码和示例目录以外的 BENCHLAB_HOME，避免更改只读样例。")
    for name in ("projects", "manuals", "data", "sessions"):
        (home / name).mkdir(parents=True, exist_ok=True)
    return home


def seed(home=HOME):
    """Add each bundled project once, without merging, resetting or overwriting."""
    ensure_home(home)
    flag = home / "data" / "examples-v3"
    if flag.exists():
        return
    for descriptor in sorted((BASE / "projects").glob("*/project.json")):
        src = descriptor.parent
        dst = home / "projects" / src.name
        if dst.exists() or src.name not in {"001", "002"}:
            continue
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            target = Path(tmp) / "example"
            shutil.copytree(src, target, ignore=shutil.ignore_patterns(
                "*.log", "chat*", "inventory.json", "quotes.json", "*-check.json",
                "build", "exports", "samples", "photos", "revisions", "backups", "*.blend*"))
            # The reference budget uses a stated scenario; personal stock starts empty.
            prices = json.loads((target / "prices.json").read_text(encoding="utf-8"))
            initial = {r["item"] + " " + r["spec"]: False for r in prices if r.get("owned")}
            (target / "inventory.json").write_text(json.dumps(initial, ensure_ascii=False), encoding="utf8")
            move_new(target,dst)
    flag.write_text("3\n", encoding="ascii")


def tools_home():
    override=os.getenv("BENCHLAB_TOOLS")
    if override:
        dest=Path(override).expanduser()
        if not dest.is_absolute():raise ValueError("BENCHLAB_TOOLS 必须为绝对路径。")
        return dest
    return Path.home()/".benchlab-tools"


def managed_only():
    return os.getenv("BENCHLAB_MANAGED_ONLY")=="1"


def find_program(name):
    special = {"lceda-pro": "BENCHLAB_EDA", "STM32_Programmer_CLI": "BENCHLAB_PROGRAMMER",
               "codex": "BENCHLAB_CODEX"}
    suffix = ".exe" if os.name == "nt" else ""
    filename = name + suffix
    key = special.get(name, "BENCHLAB_ARM_BIN")
    override = os.environ.get(key)
    if override:
        if key=="BENCHLAB_EDA" and override.lower()=="off":return None
        path = Path(override)
        if key == "BENCHLAB_ARM_BIN":
            path = path / filename
        if not path.is_absolute() or not path.is_file() or (suffix and path.suffix.lower() != suffix):
            raise ValueError(f"{key} 没有指向可用的 {filename}。请更正或移除此环境变量并重启。")
        return str(path)
    if name.startswith("arm-none-eabi-"):
        local=tools_home()/"arm-14.3/bin"/filename
        if local.is_file():return str(local)
        if managed_only():return None
    # Do not search a project or implicit working directory for executables.
    for folder in os.get_exec_path():
        if folder and Path(folder).is_absolute():
            path = Path(folder) / filename
            if path.is_file():
                return str(path)
    if os.name == "nt":
        if name == "lceda-pro":
            location = os.environ.get("ProgramFiles")
            path = Path(location) / name / filename if location else None
            if path and path.is_file():
                return str(path)
        elif name.startswith("arm-none-eabi-") or name == "STM32_Programmer_CLI":
            directory = Path(os.environ.get("SystemRoot", sys.executable)).anchor
            for path in sorted((Path(directory) / "ST").glob("STM32CubeCLT_*/*/bin/" + filename), reverse=True):
                if path.is_file():
                    return str(path)
    return None
