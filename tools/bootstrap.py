"""Create a local venv without modifying the user's existing Python installation."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import venv

BASE=Path(__file__).resolve().parents[1]
PROFILES={"core":"requirements-core.txt","full":"requirements-lab.txt","dev":"requirements.txt","mcp":"requirements-mcp.txt"}


def initialize(profile):
    if sys.version_info[:2]!=(3,12) or sys.maxsize<=2**32:
        raise RuntimeError("请先安装 Python 3.12 x64，并用 py -3.12 tools/bootstrap.py "+profile+" 重新运行。")
    dest=BASE/".venv"
    if dest.resolve().parent!=BASE or dest.is_symlink() or (hasattr(dest,"is_junction") and dest.is_junction()):
        raise RuntimeError("安装目标是链接。请从未改动的源码目录开始。")
    exe=dest/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    config=dest/"pyvenv.cfg"
    if dest.exists() and not config.is_file():
        raise RuntimeError("已有 .venv 不是完整环境。请先移到其他名称，保留旧目录后重试。")
    if not dest.exists():
        print("建立独立环境 .venv",flush=True)
        venv.EnvBuilder(with_pip=True,system_site_packages=False).create(dest)
    if not exe.is_file() or "include-system-site-packages = false" not in config.read_text().lower():
        raise RuntimeError("虚拟环境未隔离或缺少 Python。请将旧 .venv 改名后重新安装。")
    def call(*args):
        subprocess.run([str(exe),"-X","utf8",*args],cwd=BASE,check=True)
    call("-I","-c","import sys;assert sys.version_info[:2]==(3,12) and sys.maxsize>2**32 and sys.prefix!=sys.base_prefix")
    print("安装配置",profile,flush=True)
    call("-I","-m","pip","--disable-pip-version-check","install","--only-binary=:all:","--timeout","40","-r",PROFILES[profile])
    call("-I","-m","pip","check")
    call("-I","-c","from pypdf import PdfReader, PdfWriter")
    call("-c","from lab.desk import Desk;from lab.lesson import solve;assert '159.15' in solve('RC 10 kΩ 100 nF').value")
    if profile=="mcp":call("-I","tools/mcp_check.py")
    if profile in ("full","dev"):
        call("-I","-c","import unicorn,lupa.lua54,moderngl,serial,sounddevice,cv2,glcontext")
        if os.name=="nt":call("-I","-c","from pygrabber.dshow_graph import FilterGraph")
    if profile=="dev":call("-I","-c","import pytest,pymupdf")
    print("环境已验证。外部程序请在工作台的环境检查中确认。",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("profile",choices=list(PROFILES),nargs="?",default="full")
    try:initialize(parser.parse_args().profile)
    except (RuntimeError,OSError,subprocess.CalledProcessError) as error:
        print("安装中断。",error,file=sys.stderr)
        print("请查看 docs/INSTALL.md，修复后运行相同命令。未删除用户项目。",file=sys.stderr)
        raise SystemExit(1)
