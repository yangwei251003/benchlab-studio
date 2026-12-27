"""Explicit user-triggered board setup. Neither project tools nor a model can invoke this."""
from __future__ import annotations
import importlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

from PySide6.QtCore import QObject,QTimer,Signal,QCoreApplication

from .config import BASE,PYTHON
from .targets import board
from .target_tools import missing


STAGES={
    "start":"核对环境",
    "unicorn":"补齐工作台的 Unicorn",
    "package":"从上游下载并校验工具包",
    "arduino-index":"更新独立 Arduino 索引",
    "avr-core":"安装 Arduino AVR Boards",
    "pio-core":"准备隔离的 PlatformIO Core",
    "esp-platform":"下载 Espressif32 平台并编译最小工程，首次可能需要几分钟",
    "build":"编译临时自检工程",
    "replay":"回放目标固件",
    "busy":"另一个安装程序正在运行",
}
ERRORS={
    "busy":"另有安装程序在运行，完成后请重新检测。",
    "download":"请检查官方源的网络连接、可用磁盘空间和目录权限。可重试，已安装的工具会复用。",
    "integrity":"校验未通过。请核实上游包和网络，不要绕过校验。",
    "tool":"请核对依赖版本和自定义路径，查看 docs/BOARDS.md 的修复步骤。",
}


class Setup(QObject):
    """A dialog can be closed while installing. No subprocess references a widget."""
    changed=Signal()
    def __init__(self,parent):
        super().__init__(parent)
        self.timer=QTimer(self)
        self.timer.setInterval(700)
        self.timer.timeout.connect(self.poll)
        self.child=None
        self.key=None
        self.message=""
        self.out=None

    def start(self,key):
        item=board(key)
        if self.child:
            raise ValueError("已有工具配置任务。")
        script=BASE/"tools/setup_boards.py"
        if not script.is_file() or script.resolve()!=script:
            raise ValueError("安装助手不完整。请恢复完整发行包。")
        self.started=time.monotonic()
        self.key=item.key
        self.message="正在准备 "+item.short
        # The child emits only a short allowlisted JSON event stream. Keep it
        # off pipes so closing the application never breaks its downloads.
        with tempfile.NamedTemporaryFile(prefix="benchlab-setup-",suffix=".events",delete=False) as f:
            self.out=Path(f.name)
            try:
                self.child=subprocess.Popen([str(PYTHON),"-I","-X","utf8","-u",str(script),
                        "--desktop","--install","--test",item.key],cwd=BASE,stdin=subprocess.DEVNULL,
                        stdout=f,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            except OSError:
                self.message="未能启动安装助手。请检查工作台 Python 环境。"
                self.child=None
        if self.child:self.timer.start()
        else:self.out.unlink(missing_ok=True)
        self.changed.emit()

    def poll(self):
        if not self.child:return
        end=self.child.poll()
        events=[]
        try:
            with self.out.open("rb") as log:
                for line in log.read(8192).splitlines():
                    obj=json.loads(line)
                    if isinstance(obj,dict):events.append(obj)
        except (OSError,ValueError):
            pass  # Partial line while a new stage is starting.
        phases=[e.get("stage") for e in events if e.get("stage") in STAGES]
        stage=phases[-1] if phases else "start"
        name=board(self.key).short
        if end is None:
            elapsed=int(time.monotonic()-self.started)
            self.message=f"{name}  ·  {STAGES[stage]}  ·  {elapsed//60:02d}:{elapsed%60:02d}"
        else:
            self.timer.stop()
            self.child=None
            importlib.invalidate_caches()
            event=events[-1] if events else {}
            if (end==0 and event.get("stage")=="verified" and event.get("key")==self.key and
                    all(type(event.get(k))==int and event[k]>0 for k in ("checks","ticks")) and
                    not missing(board(self.key))):
                self.message=f"{name} 已配置，编译与回放通过  ·  {event['ticks']} 帧  /  {event['checks']} 项断言。可继续原任务。"
            else:
                reason="busy" if stage=="busy" else event.get("kind","tool")
                self.message=(f"{name} 的「{STAGES[stage]}」未完成。"+ERRORS.get(reason,ERRORS["tool"])+
                              f" 详细诊断可在项目根目录运行 .venv\\Scripts\\python.exe tools\\setup_boards.py --test {self.key}。")
            try:self.out.unlink(missing_ok=True)
            except OSError:pass
        self.changed.emit()


def setup():
    app=QCoreApplication.instance()
    if not hasattr(app,"_benchlab_setup"):app._benchlab_setup=Setup(app)
    return app._benchlab_setup
