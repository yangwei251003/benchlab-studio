"""Lightweight diagnostics also usable before Qt is installed."""
from __future__ import annotations

import importlib
import importlib.metadata
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from .config import find_program, HOME, available
from .assistant import FLAGS, codex_exe


def inspect_runtime(run_cli=False,home=HOME):
    rows=[]
    def row(name, status, detail, fix, required=False):
        rows.append(dict(name=name,status=status,detail=detail,fix=fix,required=required))
    supported=sys.platform=="win32" and sys.version_info[:2]==(3,12) and sys.maxsize>2**32
    row("Python", "ready" if supported else "other",f"{platform.system()} {platform.machine()} · {platform.python_version()}",
        "已验证 Windows x64 / Python 3.12。其他组合尚未列入支持范围。",True)
    try:
        import tempfile
        home.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryFile(dir=home) as f:f.write(b"OK")
        row("用户目录","ready","可读写 · 项目与程序分离","",True)
    except OSError:
        row("用户目录","missing","无法写入","将 BENCHLAB_HOME 指向可写的个人目录后重新打开。",True)
    features=[
        ("桌面与图纸",True,[("PySide6.QtWidgets","PySide6-Essentials"),("markdown","Markdown"),("numpy","numpy"),("shapely.geometry","shapely")]),
        ("可选 MCP 接口",False,[("mcp.server.fastmcp","mcp")]),
        ("开放硬件台架",False,[("lupa.lua54","lupa")]),
        ("ARM 指令仿真",False,[("unicorn","unicorn")]),
        ("三维视图",False,[("moderngl","moderngl"),("glcontext","glcontext")]),
        ("PDF 读写",True,[("pypdf","pypdf")]),
        ("实验镜头",False,[("cv2","opencv-python"),("pygrabber","pygrabber"),("comtypes","comtypes")]),
        ("串口和音频",False,[("serial","pyserial"),("sounddevice","sounddevice")]),
    ]
    for title,req,libs in features:
        issues=[]
        good=[]
        for module,package in libs:
            try:
                if not available(module):raise ImportError
                if run_cli and module not in ("comtypes","pygrabber"):importlib.import_module(module)
                good.append(package+" "+importlib.metadata.version(package))
            except (ImportError,OSError,RuntimeError,importlib.metadata.PackageNotFoundError,AttributeError):
                issues.append(package)
        status="missing" if issues else "ready"
        if title=="可选 MCP 接口" and issues:
            row(title,"missing","仅供外部 Agent 使用，桌面助手无需此项","需要时运行 install.cmd mcp，自动测试本地 stdio 接口。")
            continue
        detail="缺少或无法加载 "+"、".join(issues) if issues else " · ".join(good)
        row(title,status,detail,("执行 install.cmd "+("core" if req else "full")+" 后重启工作台。") if issues else "",req)
    commands=[
        ("Codex","codex","用 ChatGPT 登录原生 Codex，安装后点连接。也可指定 BENCHLAB_CODEX。"),
        ("ARM GCC","arm-none-eabi-gcc","安装 STM32CubeCLT，或指定 BENCHLAB_ARM_BIN 为工具链 bin 目录。"),
        ("固件转换","arm-none-eabi-objcopy","在工具链目录中确认 objcopy 组件。"),
        ("符号读取","arm-none-eabi-nm","仓储车与开放式 I/O 场景需要 nm。检查 STM32CubeCLT 工具链。"),
        ("ST-Link","STM32_Programmer_CLI","安装 STM32CubeProgrammer 和驱动，或指定 BENCHLAB_PROGRAMMER。"),
        ("嘉立创 EDA","lceda-pro","软件内置几何初检。需要官方格式检查时安装专业版并指定 BENCHLAB_EDA。")]
    for title,name,fix in commands:
        try:
            path=codex_exe() if name=="codex" else find_program(name)
            if not path:
                row(title,"missing","未发现命令",fix)
                continue
            note="已找到程序"
            status="found"
            if run_cli and name not in ("lceda-pro","STM32_Programmer_CLI"):
                result=subprocess.run([path,"--version"],capture_output=True,timeout=12,creationflags=FLAGS)
                if result.returncode:raise ValueError("命令版本检查失败")
                lines=result.stdout.decode("utf8","replace").strip().splitlines()
                if not lines:raise ValueError("命令无版本输出")
                note=lines[0][:100];status="ready"
            if name=="codex":note+=" · 登录状态请点连接确认"
            if name=="lceda-pro":note+=" · 文件格式在生成后验证"
            if name=="STM32_Programmer_CLI":note+=" · 设备连接需在工程页核对"
            row(title,status,note,"")
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired):
            row(title,"missing","未发现或无法调用",fix)
    from .target_tools import missing
    from .targets import BOARDS
    for b in BOARDS.values():
        absent=missing(b)
        row(b.short+" · "+b.tool,"missing" if absent else "found",
            ("待配置 "+"、".join(absent)) if absent else "仅发现依赖，编译与回放请点主控自检",
            "查看「主控与工具」和 docs/BOARDS.md，补齐后重新检测。" if absent else "")
    return rows


def explain(message):
    raw=str(message)
    lower=raw.casefold()
    for target,reply in [
        (("scenarios.json","期望 ","过滤后输入","逐帧"),"从文件与版本查看 scenarios.json 和应用源码。按首个失败场景的步骤核对持续时间、极性、滤波与状态转换，再从复位重跑。"),
        (("io.json","io_plan","logic.c","io.h"),"打开工程对话，保留现有实现，按 I/O 定义修复联动图纸、应用逻辑与场景，完成后重跑验证。"),
        (("pypdf",),"运行 install.cmd core 修复 PDF 读写，重启后继续原项目。"),
        (("unicorn","opencv","pygrabber","no module","moderngl","serial","sounddevice"),
         "运行 install.cmd full 安装实验组件。重启后从该项目点「重跑验证」。"),
        (("platformio","espressif32","riscv32-esp"),
         "在「主控与工具」检查 PlatformIO 及板卡包，用 setup_boards.py --install c3 修复后重跑自检。"),
        (("arduino","avr8js","avr-","node.js"),
         "检查 Arduino CLI、AVR Boards、Node.js 和 AVR8js。主控自检通过后回到本工程继续。"),
        (("pico sdk","pico_sdk","ninja","cmake"),
         "检查原版 Pico SDK、CMake、Ninja 与 Arm GCC。重新检测后从原工程继续。"),
        (("arm-none-eabi","stm32cube","gcc"),
         "检查环境页的 ARM 工具链。安装 STM32CubeCLT，或把 BENCHLAB_ARM_BIN 指向正确的 bin 目录，重启再试。"),
        (("codex","账号","配额","额度","app-server"),
         "打开本机 Codex 核实登录、网络和额度。回到这里点连接，可继续上一条问题或用本地工具。"),
        (("嘉立创","lceda","easyeda"),"先核对 EDA 专业版 CLI 和设计文件。可设 BENCHLAB_EDA=off 仅做本地几何初检，官方格式仍待复核。"),
        (("pcb","epcb","assembly.json","board.json","引脚","网络","pins.h","bom.csv","prices.json"),
         "保留当前文件，先对照电路定义和已有版本。可用「修改电路」生成独立副本，或修好原文件后重跑。"),
        (("permission","权限","拒绝访问"),"检查个人工作目录是否可写，关掉占用输出文件的程序后重试。"),
        (("error:","main.c","firmware","linker","编译"),
         "在项目中打开固件，按错误里的文件名和行号修复。可请 Codex 读取日志、修正后再验证。")]:
        if any(k in lower for k in target):return reply
    return "当前资料已保留。请检查工程记录和环境状态，修复后在原工程内继续。"
