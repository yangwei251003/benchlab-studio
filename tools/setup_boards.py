"""Optional, per-user toolchains for the Windows x64 build. No login or device access.

Without --install only report missing dependencies. An explicit invocation may
fetch trusted upstream packages. Never load dependency declarations from a project.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
import venv
import zipfile

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from lab.target_tools import MANAGED, PIO_VERSION, SDK_VERSION, AVR8JS_VERSION, discover, missing
from lab.targets import BOARDS,board
from lab.fsops import move_new

_events=None


def event(stage,**values):
    """Only status codes, board keys and diagnostic counts reach the desktop."""
    if _events is not None:
        print(json.dumps(dict(stage=stage,**values),ensure_ascii=True),file=_events,flush=True)


@contextmanager
def install_lock():
    """One mutation of the managed tool directory at a time, even across clients."""
    if os.name!="nt":
        raise ValueError("一键安装仅支持 Windows x64。")
    import msvcrt
    if MANAGED.resolve()!=MANAGED or MANAGED==Path(MANAGED.anchor):
        raise ValueError("请选择独立的普通目录。")
    MANAGED.mkdir(exist_ok=True,parents=True)
    lock=destination(".install-lock")
    with lock.open("a+b") as f:
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as err:
            event("busy")
            raise ValueError("正在安装另一套工具。请等它完成，重新检测后再试。") from err
        yield


SDK_REV="079c6f39023649b154152db30f1d781e884879bc"
# Key, distribution URL, upstream file digest, single top directory, relative validation file.
PACKAGES={
    "arm-14.3":("https://developer.arm.com/-/media/Files/downloads/gnu/14.3.rel1/binrel/"
                "arm-gnu-toolchain-14.3.rel1-mingw-w64-x86_64-arm-none-eabi.zip",
        "864c0c8815857d68a1bbba2e5e2782255bb922845c71c97636004a3d74f60986",False,"bin/arm-none-eabi-gcc.exe"),
    "ninja":("https://github.com/ninja-build/ninja/releases/download/v1.13.1/ninja-win.zip",
        "26a40fa8595694dec2fad4911e62d29e10525d2133c9a4230b66397774ae25bf",False,"ninja.exe"),
    "cmake":("https://github.com/Kitware/CMake/releases/download/v4.3.1/cmake-4.3.1-windows-x86_64.zip",
        "03a610be931546474e46a442d171ef10532f4fc847de9cf76b7a8065bbef6a23",True,"bin/cmake.exe"),
    "pico-sdk-"+SDK_VERSION:(f"https://codeload.github.com/raspberrypi/pico-sdk/zip/{SDK_REV}",
        "9099bba9a43462d6d0db66745700d5ac019925a22d0c83aac3da8a7a35d61941",True,"pico_sdk_init.cmake"),
    "node":("https://nodejs.org/dist/v24.15.0/node-v24.15.0-win-x64.zip",
        "cc5149eabd53779ce1e7bdc5401643622d0c7e6800ade18928a767e940bb0e62",True,"node.exe"),
    "arduino-cli":("https://github.com/arduino/arduino-cli/releases/download/v1.2.0/arduino-cli_1.2.0_Windows_64bit.zip",
        "aab5a4a7c03ab66b4dcfb3b8641553d56444b4ebceb839f44c5e9eb94cf512c6",False,"arduino-cli.exe"),
    "node_modules/avr8js":(f"https://registry.npmjs.org/avr8js/-/avr8js-{AVR8JS_VERSION}.tgz",
        "df80665ab20c7a724e53f8cff7938393d7a93cc80d4ec804c9350c210364717b1d342c6ee2ed1083cb44c0763429eb6ca144ffd624f4a1af83fb29c7c7a37fd0",
        True,"dist/cjs/index.js"),
}


def destination(name):
    dest=MANAGED/name
    if (not dest.is_absolute() or dest.resolve()!=dest or ".." in Path(name).parts or
        not dest.resolve().is_relative_to(MANAGED.resolve()) or dest==MANAGED):
        raise ValueError("工具目录不可为链接或越出指定目录。")
    return dest


def check_name(name):
    path=PurePosixPath(name)
    if (not path.parts or path.is_absolute() or ".." in path.parts or ":" in name or "\\" in name or
            any(s.endswith((" ",".")) or PureWindowsPath(s).is_reserved() for s in path.parts)):
        raise ValueError("压缩包成员路径无效。")


def unpack(file,folder,tgz=False):
    if tgz:
        with tarfile.open(file,"r:gz") as tar:
            members=tar.getmembers()
            if sum(m.size for m in members)>64*1024**2:raise ValueError("工具包超出大小限制。")
            for m in members:
                check_name(m.name)
                if not (m.isfile() or m.isdir()):raise ValueError("工具包不允许链接。")
            tar.extractall(folder,members=members,filter="data")
    else:
        with zipfile.ZipFile(file) as z:
            if sum(m.file_size for m in z.filelist)>3*1024**3:raise ValueError("工具包超出大小限制。")
            for m in z.filelist:
                check_name(m.orig_filename)
                if m.orig_filename!=m.filename:raise ValueError("压缩包成员路径无效。")
                if stat.S_ISLNK(m.external_attr>>16):raise ValueError("工具包不允许链接。")
            z.extractall(folder)


def fetch(url,digest,dest):
    cache=os.getenv("BENCHLAB_ARCHIVES")
    if cache:
        local=Path(cache)/(digest+".archive")
        if not local.is_absolute():raise ValueError("BENCHLAB_ARCHIVES 需要绝对目录。")
        if local.is_file():
            shutil.copyfile(local,dest)
            verify_file(digest,dest)
            return
    try:
        with urllib.request.urlopen(url,timeout=75) as body, dest.open("wb") as out:
            if not body.geturl().startswith("https://"):raise ValueError("下载重定向不安全。")
            while chunk:=body.read(1024*1024):
                out.write(chunk)
                if out.tell()>1024**3:raise ValueError("下载超出大小限制。")
    except OSError:
        # Windows' native TLS stack can read organization-managed trust stores.
        curl=Path(os.environ.get("SystemRoot",""))/"System32/curl.exe"
        if not curl.is_absolute() or not curl.is_file():raise
        subprocess.run([curl,"--disable","--fail","--silent","--show-error","--location","--proto","=https",
                        "--proto-redir","=https","--max-filesize","1073741824","--max-time","1200",
                        "--output",dest,url],check=True,timeout=1220)
    verify_file(digest,dest)


def verify_file(digest,dest):
    with dest.open("rb") as f:
        actual=hashlib.file_digest(f,"sha512" if len(digest)==128 else "sha256").hexdigest()
    if actual!=digest:raise ValueError("下载校验失败，文件未安装。请核实网络与上游发行版。")


def install_zip(name):
    url,digest,single,marker=PACKAGES[name]
    dest=destination(name)
    if (dest/marker).is_file():return
    if dest.exists():raise ValueError(f"{name} 已存在但不完整。请保留旧目录并改名后重试。")
    event("package",name=name)
    print("下载并验证",name,flush=True)
    with tempfile.TemporaryDirectory(dir=MANAGED,prefix=".pkg-") as tmp:
        data=Path(tmp)/"package"
        extracted=Path(tmp)/"contents"
        fetch(url,digest,data)
        unpack(data,extracted,url.endswith(".tgz"))
        root=extracted
        if single:
            children=list(extracted.iterdir())
            if len(children)!=1:raise ValueError("工具包目录结构不符。")
            root=children[0]
        if not (root/marker).is_file():raise ValueError(f"{name} 缺少 {marker}。")
        dest.parent.mkdir(parents=True,exist_ok=True)
        move_new(root,dest)
    print("已安装",name,flush=True)


def run(cmd,env,cwd,timeout=2400):
    subprocess.run([str(x) for x in cmd],env=env,cwd=cwd,timeout=timeout,check=True,stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL if _events else None,stderr=subprocess.DEVNULL if _events else None,
                   creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))


def install_avr(b):
    deps=discover(b)
    for name,k in (("Arduino CLI","arduino-cli"),("Node.js","node"),("AVR8js "+AVR8JS_VERSION,"node_modules/avr8js")):
        if not deps[name]:install_zip(k)
    deps=discover(b)
    if not deps["arduino:avr"] or not deps["avr-objcopy"]:
        if os.environ.get("ARDUINO_DIRECTORIES_DATA") or not deps["Arduino CLI"]:
            raise ValueError("检测到自定义路径。请在对应 Arduino CLI 中安装 arduino:avr，或修复路径后重试。")
        print("在独立板卡目录安装 Arduino AVR Boards 1.8.6",flush=True)
        data=destination("arduino-data")
        env={k:v for k,v in os.environ.items() if not k.upper().startswith("ARDUINO_")}
        env.update(ARDUINO_NETWORK_CONNECTION_TIMEOUT="900s",ARDUINO_DIRECTORIES_DATA=str(data),ARDUINO_DIRECTORIES_DOWNLOADS=str(data/"staging"),
                   ARDUINO_DIRECTORIES_USER=str(destination("arduino-user")))
        # The CLI does not inherit HTTPS_PROXY in all releases. Pass it only to
        # this process. Leave authenticated proxies and bypass rules alone.
        proxy=urllib.request.getproxies().get("https","")
        url=urllib.parse.urlsplit(proxy)
        if (url.scheme in ("http","https") and url.hostname and url.username is None and
                url.path in ("","/") and not url.query and not url.fragment and
                not urllib.request.proxy_bypass("downloads.arduino.cc")):
            env["ARDUINO_NETWORK_PROXY"]=proxy
        event("arduino-index")
        run([deps["Arduino CLI"],"core","update-index"],env,MANAGED)
        event("avr-core")
        run([deps["Arduino CLI"],"core","install","arduino:avr@1.8.6"],env,MANAGED)


def install_pio(b):
    deps=discover(b)
    if not any(x for x in missing(b,deps,build_only=True)):return
    if os.getenv("BENCHLAB_PIO") or os.getenv("BENCHLAB_PIO_CORE"):
        raise ValueError("请先核对自定义 PlatformIO 路径，自动安装只写入工作台工具目录。")
    event("pio-core")
    prefix=destination("pio-env")
    if not prefix.exists():
        venv.EnvBuilder(with_pip=True).create(prefix)
    python=prefix/"Scripts/python.exe"
    if not python.is_file() or not (prefix/"pyvenv.cfg").is_file():raise ValueError("pio-env 不是有效的独立环境。")
    core=destination("pio-core")
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(("PLATFORMIO_", "PIO_", "PYTHON"))}
    env.update(PLATFORMIO_CORE_DIR=str(core),PLATFORMIO_BUILD_CACHE_DIR=str(core/"bench-cache"),
               PLATFORMIO_SETTING_ENABLE_TELEMETRY="No",PLATFORMIO_SETTING_CHECK_PROJECT_LIBDEPS="No",
               PYTHONUTF8="1")
    print("安装独立 PlatformIO Core 与 Espressif32 工具链。首次下载较大。",flush=True)
    run([python,"-I","-m","pip","--isolated","install","--disable-pip-version-check",
         "--index-url","https://pypi.org/simple","--only-binary=:all:","platformio=="+PIO_VERSION],env,MANAGED)
    event("esp-platform")
    with tempfile.TemporaryDirectory(prefix="bl-pio-") as tmp:
        p=Path(tmp)
        (p/"carrier").mkdir()
        shutil.copyfile(BASE/"firmware/ports/platformio.ini",p/"platformio.ini")
        (p/"carrier/board.cpp").write_text("#include <Arduino.h>\nvoid setup(){}\nvoid loop(){delay(1);}\n",encoding="ascii")
        run([prefix/"Scripts/pio.exe","run","-e","esp32c3","-j","6"],env,p)


def install(b):
    if sys.platform!="win32" or platform.machine().upper() not in ("AMD64","X86_64") or sys.version_info[:2]!=(3,12):
        raise ValueError("自动安装仅支持 Windows x64 和 Python 3.12。其它平台请按文档手动验证。")
    if MANAGED.resolve()!=MANAGED or MANAGED==Path(MANAGED.anchor):
        raise ValueError("请选择独立的普通目录。")
    MANAGED.mkdir(parents=True,exist_ok=True)
    if "Unicorn" in missing(b):
        # Never install into system Python or an arbitrary virtual environment.
        if Path(sys.prefix).resolve()!=(BASE/".venv").resolve() or sys.base_prefix==sys.prefix:
            raise ValueError("请用项目的 .venv 联网安装或运行 install.cmd full 补齐 Unicorn。")
        event("unicorn")
        print("工作台独立 Python 环境补充 Unicorn",flush=True)
        run([sys.executable,"-I","-m","pip","--isolated","install","--disable-pip-version-check",
             "--index-url","https://pypi.org/simple","--only-binary=:all:","unicorn==2.1.4"],
            os.environ.copy(),BASE)
        import importlib
        importlib.invalidate_caches()
    if b.backend=="avr":
        install_avr(b)
    elif b.backend=="pio":
        install_pio(b)
    else:
        deps=discover(b)
        if not all(deps[k] for k in deps if k.startswith("arm-none-eabi-")):install_zip("arm-14.3")
        if b.backend=="pico":
            for dep,key in (("Pico SDK","pico-sdk-"+SDK_VERSION),("CMake","cmake"),("Ninja","ninja")):
                if not deps[dep]:install_zip(key)


def main():
    cli=argparse.ArgumentParser(description="按所选主控检查工具，显式 --install 允许联网安装缺少的工具。")
    cli.add_argument("--install",action="store_true",help="联网获取缺项，不操作硬件、账号或全局 PATH。")
    cli.add_argument("--desktop",action="store_true",help=argparse.SUPPRESS)
    cli.add_argument("--test",action="store_true",help="在临时工程编译并回放。")
    cli.add_argument("targets",nargs="*",metavar="BOARD",help=" ".join(BOARDS))
    args=cli.parse_args()
    if args.install and not args.targets:cli.error("请指明需要安装的主控，例如 --install pico。")
    try:
        choices=[board(x) for x in dict.fromkeys(args.targets or BOARDS)]
    except ValueError as err:
        cli.error(str(err))
    if args.desktop:
        global _events
        if len(choices)!=1 or not (args.install and args.test):cli.error("桌面安装需要单一板卡并执行自检。")
        _events=sys.stdout
        sys.stdout=open(os.devnull,"w",encoding="utf8")
        event("start",key=choices[0].key)
    failed=[]
    attempted=set()
    for b in choices:
        try:
            if args.install and b.backend not in attempted:
                attempted.add(b.backend)
                with install_lock():install(b)
            absent=missing(b)
            if absent:raise ValueError("未发现 "+"、".join(absent)+"。参见 docs/BOARDS.md，Unicorn 由 install.cmd full 安装。")
            print(b.key,b.name,"已发现依赖",flush=True)
            if args.test:
                from lab.target_check import exercise
                event("build")
                def notify(msg):
                    print(msg,flush=True)
                    if "指令" in msg:event("replay")
                report=exercise(b,notify)
                event("verified",ticks=report["ticks"],checks=report["checks"],key=b.key)
                print(json.dumps(report,ensure_ascii=False),flush=True)
        except (ValueError,OSError,RuntimeError,subprocess.SubprocessError,zipfile.BadZipFile,tarfile.TarError) as err:
            event("error",kind=("download" if isinstance(err,(OSError,subprocess.SubprocessError))
                                else "integrity" if "校验" in str(err) else "tool"))
            print(b.name,"未完成",err,flush=True)
            failed.append(b.key)
    if failed:
        print("原工程已保留。补齐缺项后可单独重试",*failed,flush=True)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
