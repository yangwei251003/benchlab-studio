"""Qt board comparison, discovery and real offline diagnostic. No hardware access."""
from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal, QSize
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QComboBox, QDialog, QGridLayout,
                               QHBoxLayout, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from .board_art import board_art
from .canvas import rect, text, disc, line, init_painter, INK, MUTE, LEFT, TEAL, AMBER, RIGHT
from .selection import compare, conflicts, summary
from .style import box, button, label, row, scroll, external
from .target_tools import discover, missing
from .targets import BOARDS
from .target_setup import setup


class BoardTag(QAbstractButton):
    """Keyboard-accessible card. The drawing is decorative; the accessible name has all data."""
    def __init__(self, b, full=False):
        super().__init__()
        self.b=b
        self.full=full
        self.setMinimumSize(284,112 if full else 78)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setObjectName("board-"+b.key)
        self.absent=missing(b)
        self.refresh({})

    def bind_hint(self, label):
        self.hint=label
        self.show_hint()

    def show_hint(self):
        if hasattr(self,"hint"):
            self.hint.setText("需补齐　"+"、".join(self.absent)+"。点板卡查看配置，工程可先保存。" if self.absent else "")
            self.hint.setVisible(bool(self.absent))

    def recheck(self):
        if setup().child:return
        self.absent=missing(self.b)
        self.refresh(self.requirements)
        self.show_hint()

    def sizeHint(self):
        return QSize(338,118 if self.full else 80)

    def refresh(self, req):
        self.requirements=req
        self.reasons=conflicts(self.b,req)
        text_status=("、".join(self.reasons) if self.reasons else
                     "缺少 "+"、".join(self.absent) if self.absent else "已找到依赖")
        self.setAccessibleName(summary(self.b)+"。"+text_status)
        self.setToolTip(self.accessibleName()+"\n点击查看引脚、工具和自检。")
        self.update()

    def enterEvent(self, event):
        super().enterEvent(event);self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event);self.update()

    def paintEvent(self, _):
        p=QPainter(self)
        init_painter(p)
        b=self.b
        w=self.width();h=self.height()
        hot=self.isChecked() or self.hasFocus()
        rect(p,1,1,w-2,h-2,"#edfaf4" if hot else "#f4faf8" if self.underMouse() else "#f7faf9",
             12,TEAL if hot else "#aacfc3" if self.underMouse() else "#dbe9e5",1.8 if hot else 1)
        wide=w>=550 and not self.full
        x=116 if wide else min(103,int(w*.29))
        board_art(p,b,9,9,x-16,h-45 if self.full else h-18)
        room=w-x-14
        y=8 if self.full else 9
        text(p,b.name,x,y,room,25,16,INK,True,LEFT)
        text(p,b.chip+"    ·    "+b.volts,x,y+24,room,17,13,MUTE,False,LEFT)
        text(p,b.tool,x,y+42,room,19,13,TEAL,True,LEFT)
        status="条件不符" if self.reasons else "待配置" if self.absent else "依赖已发现"
        ink=AMBER if self.reasons or self.absent else TEAL
        if self.full:
            line(p,[(13,h-37),(w-13,h-37)],"#d7e5e0",1)
            text(p,f"{b.maximum} 路输入   ·   {b.sram//1024} KiB RAM",14,h-34,w-114,30,12,INK,True,LEFT)
            disc(p,w-88,h-19,3.5,ink)
            text(p,status,w-81,h-34,68,30,12,ink,True,RIGHT)
        elif wide:
            text(p,f"{b.maximum} 路数字输入  /  {b.sram//1024} KiB RAM",w-280,15,255,24,13,INK,True,RIGHT)
            text(p,status+"    ›  选型与自检",w-293,41,268,22,13,ink,True,RIGHT)
        p.end()


class TestRun(QThread):
    progress=Signal(str)
    done=Signal(bool,str)
    def __init__(self,b,parent):
        super().__init__(parent)
        self.b=b
    def run(self):
        try:
            from .target_check import exercise
            result=exercise(self.b,self.progress.emit)
            self.done.emit(True,f"{self.b.short} 编译与回放通过  ·  {result['ticks']} 帧  /  "
                               f"{result['checks']} 项断言  ·  {result['seconds']} 秒\n{result['build']}")
        except Exception as error:
            self.done.emit(False,str(error)[:620])


HINT={
    "avr":"Arduino IDE 2 或 Arduino CLI，请安装 Arduino AVR Boards。回放使用 Node.js 及 AVR8js。",
    "pio":"需要 PlatformIO Core、Espressif32 平台及 Arduino 框架和 Unicorn。用 setup_boards.py --install c3 配置。",
    "pico":"需要 Arm GCC、CMake、Ninja、Pico SDK 和 Unicorn。可复用现有 Arm 工具。",
    "stm32":"使用 Arm GCC、nm、objcopy 和 Unicorn。只有实机操作需要 ST-Link 和 STM32CubeProgrammer。"
}


class BoardDialog(QDialog):
    def __init__(self,parent,selected=None,requirements=None):
        super().__init__(parent)
        self.setWindowTitle("BenchLab   /   主控与工具")
        self.setMinimumSize(740,526)
        self.resize(964,838)
        self.run_thread=None
        self.selection=selected
        req=requirements or {}
        self.buttons={}
        self.results={}
        self.install=setup()
        self.install.changed.connect(self.on_setup)
        outer=QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        panel,l=box("bg",21,12)
        outer.addWidget(scroll(panel))
        l.addLayout(row(label("主控与工具","pageHeading"),None,
                        button("重新检测",self.rescan,"plain","refresh"),button("关闭",self.reject,"plain")))
        l.addWidget(label("按逻辑电平和规模比较。这里的筛选只用于查看，项目主控在新对话选择方案时锁定。","muted",True))
        self.volts=QComboBox()
        self.volts.setAccessibleName("逻辑电平")
        self.volts.addItems(["不限电平","3.3 V","5 V"])
        self.volts.setCurrentIndex({None:0,"3V3":1,"5V":2}.get(req.get("voltage"),0))
        self.count=QSpinBox();self.count.setAccessibleName("数字输入数")
        self.count.setRange(0,128);self.count.setValue(req.get("inputs",1));self.count.setSuffix(" 路")
        self.knob=QCheckBox("旋钮");self.knob.setChecked(req.get("pot",False))
        self.scale=QCheckBox("HX711 全桥");self.scale.setChecked(req.get("hx711",False))
        self.swd=QCheckBox("ST-Link 读回");self.swd.setChecked(req.get("swd",False))
        self.lights=QSpinBox();self.lights.setRange(0,32);self.lights.setValue(req.get("leds",0))
        self.lights.setAccessibleName("指示灯数");self.lights.setSuffix(" 个")
        self.display=QCheckBox("OLED");self.display.setChecked(req.get("oled",False))
        self.motor=QCheckBox("舵机");self.motor.setChecked(req.get("servo",False))
        self.other={k:v for k,v in req.items() if k in ("ram","prefer","unsupported")}
        l.addLayout(row(self.volts,label("输入","h3"),self.count,6,label("灯","h3"),self.lights,
                        6,self.display,self.motor,self.knob,self.scale,self.swd,None))
        if self.other:
            active=[]
            if "ram" in req:active.append(f"静态 RAM 至少 {req['ram']} B")
            if "prefer" in req:active.append("优先复用 "+BOARDS[req["prefer"]].short)
            if req.get("unsupported"):active.append("未支持 "+"、".join(req["unsupported"]))
            l.addWidget(label("  ·  ".join(active),"small",True))
        grid=QGridLayout();grid.setSpacing(10)
        for i,(key,b) in enumerate(BOARDS.items()):
            btn=BoardTag(b,True);btn.setCheckable(True)
            btn.clicked.connect(lambda checked=False,key=key:self.choose(key))
            self.buttons[key]=btn
            grid.addWidget(btn,i//2,i%2)
        if len(self.buttons)%2:
            panel,stack=box("card",13,3)
            self.summary=label("","h3",True)
            self.recommend=label("","small",True)
            self.best_button=button("",self.best_match,"plain","arrow")
            stack.addWidget(self.summary);stack.addWidget(self.recommend)
            stack.addLayout(row(self.best_button,None))
            grid.addWidget(panel,len(self.buttons)//2,1)
        l.addLayout(grid)
        card,c=box("card",16,7)
        self.title=label("","section")
        self.install_btn=button("联网补齐并自检",self.fetch,"primary","arrow")
        self.install_btn.setToolTip("仅从受支持软件源按需安装。使用当前用户的工具目录与工作台独立 Python 环境。")
        self.test_btn=button("编译与回放自检",self.start,"primary","play")
        c.addLayout(row(self.title,None,button("原厂资料",lambda:external(BOARDS[self.selection].source),"plain","arrow"),self.install_btn,self.test_btn))
        self.fit=label("","deskText",True);self.pins=label("","muted",True)
        self.detail=label("","muted",True);self.fix=label("","tip",True)
        self.check=label("","deskText",True)
        self.setup_note=label("","tip",True)
        for item in (self.fit,self.pins,self.detail,self.fix,self.check):c.addWidget(item)
        c.addWidget(self.setup_note)
        l.addWidget(card)
        l.addWidget(label("自检只在临时目录构建并执行目标固件，不访问实物。图形为辨识示意，准确引脚以端子表和板卡丝印为准。","small",True))
        l.addStretch()
        for s in (self.volts.currentIndexChanged,self.count.valueChanged,self.scale.toggled,self.knob.toggled,self.swd.toggled,
                  self.lights.valueChanged,self.motor.toggled,self.display.toggled):
            s.connect(self.update_filters)
        self.update_filters()

    def rescan(self):
        self.results.clear()
        for tag in self.buttons.values():tag.absent=missing(tag.b)
        self.update_filters()

    def best_match(self):
        if self.best:
            self.choose(self.best)
            self.buttons[self.best].setFocus()

    def update_filters(self,*_):
        req=dict(self.other,inputs=self.count.value(),pot=self.knob.isChecked(),hx711=self.scale.isChecked(),swd=self.swd.isChecked(),
                 leds=self.lights.value(),oled=self.display.isChecked(),servo=self.motor.isChecked())
        if self.volts.currentIndex():req["voltage"]=("","3V3","5V")[self.volts.currentIndex()]
        options=[r for r in compare(req) if not r["conflicts"]]
        self.best=options[0]["target"] if options else None
        if self.selection is None:self.selection=self.best or next(iter(BOARDS))
        if hasattr(self,"summary"):
            count=len(options)
            self.summary.setText(f"{count} / {len(self.buttons)} 符合条件" if count else "没有满足全部条件的板卡")
            self.best_button.setVisible(bool(count))
            if self.best:
                b=BOARDS[self.best]
                room=options[0]
                self.recommend.setText(f"按输入和外设预留 {room['columns']}/63 列，最多配 {room['max_leds_for_inputs']} 灯。"
                                       f"{b.short} 单板约 ¥{b.price[0]}–{b.price[1]}。")
                self.best_button.setText("查看 "+b.short)
            else:
                self.recommend.setText("点任一板卡查看冲突原因。可在新对话中请 Codex 评估分板方案或其它主控。")
        for tag in self.buttons.values():tag.refresh(req)
        self.choose(self.selection)

    def choose(self,key):
        self.selection=key
        b=BOARDS[key];tag=self.buttons[key]
        for k,item in self.buttons.items():item.setChecked(k==key)
        self.title.setText(b.short+"   /   "+b.cpu+"   ·   "+b.clock)
        self.fit.setText(("条件不符，"+"、".join(tag.reasons)+"。" if tag.reasons else "符合筛选条件。")
                         +b.fit+f" 板卡估价 ¥{b.price[0]}–{b.price[1]}。")
        self.pins.setText("输入    "+"  ".join(b.pins)+("\nHX711 占用 PB10 / PB11，输入最多 12 路。" if b.bridge else "")+
                         "\n指示灯    "+"  ".join(b.lamps)+"      舵机    "+b.pwm+"      时钟 / 数据    "+b.scl+" / "+b.sda+
                         "      电源    "+b.rail_pin+
                         (f"\nB10K 旋钮    {b.knob}    0–{b.adc_max} 码，选配后最多 {b.digital_limit(pot=True)} 路数字输入。" if b.knob else ""))
        self.detail.setText(b.boundary+" "+b.boot)
        self.fix.setText(("缺少 "+"、".join(tag.absent)+"。"+HINT[b.backend]+" 参见安装指南的主控章节。"
                          if tag.absent else "已发现    "+"  ·  ".join(discover(b))))
        busy=bool(self.install.child)
        self.install_btn.setVisible(bool(tag.absent))
        self.install_btn.setEnabled(not busy and not self.running())
        self.test_btn.setVisible(not tag.absent)
        self.test_btn.setEnabled(not tag.absent and not self.running() and not busy)
        if tag.absent and not busy:
            self.fix.setText(self.fix.text()+"\n点击「联网补齐并自检」后才访问上游软件源。仅写入用户工具目录与工作台独立环境，部分平台需数 GB。")
        self.setup_note.setVisible(bool(self.install.message))
        self.setup_note.setText(self.install.message+("。可关闭本页，安装会在后台继续。" if busy else ""))
        self.check.setText(self.results.get(key,"本次未运行自检。"))
        self.check.setVisible(key in self.results)

    def on_setup(self):
        if not self.install.child:
            self.results.pop(self.install.key,None)
            for tag in self.buttons.values():tag.absent=missing(tag.b)
            self.update_filters()
        else:
            self.setup_note.setText(self.install.message+"。可关闭本页，安装会在后台继续。")
            self.setup_note.show()
            self.install_btn.setEnabled(False)
            self.test_btn.setEnabled(False)

    def fetch(self):
        if self.install.child or self.running() or not self.buttons[self.selection].absent:return
        try:self.install.start(self.selection)
        except (ValueError,OSError) as error:
            self.setup_note.setText("配置未开始。"+str(error)[:150])
            self.setup_note.show()

    def running(self):
        return self.run_thread is not None and self.run_thread.isRunning()

    def start(self):
        if self.running() or self.install.child:return
        key=self.selection
        def show(message):
            self.results[key]=message
            if key==self.selection:
                self.check.setText(message);self.check.show()
        self.test_btn.setEnabled(False)
        show("核对工具与可用空间…")
        self.run_thread=TestRun(BOARDS[key],self)
        self.run_thread.progress.connect(show,Qt.QueuedConnection)
        self.run_thread.done.connect(lambda ok,s:show(s if ok else "自检未通过。"+s),Qt.QueuedConnection)
        self.run_thread.finished.connect(lambda:self.choose(self.selection))
        self.run_thread.start()

    def reject(self):
        if self.running():
            self.check.setText("自检仍在运行。完成后可关闭，本次不会写入硬件。");self.check.show()
            return
        super().reject()


def open_boards(parent,selected=None,requirements=None):
    dialog=BoardDialog(parent,selected,requirements)
    dialog.exec()
    dialog.deleteLater()


def badge(parent,key,requirements=None):
    tag=BoardTag(BOARDS[key])
    if requirements:tag.refresh(requirements)
    # Connect to a QObject-bound method instead of capturing discarded project cards.
    setup().changed.connect(tag.recheck)
    tag.clicked.connect(lambda:open_boards(parent,key,requirements))
    return tag
