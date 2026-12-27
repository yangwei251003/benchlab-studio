"""Native, offline UI checks for target selection, dense wiring and file delivery.

No Codex, USB, physical boards or camera. Add --full to exercise each installed toolchain.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback
import time

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
dest=BASE/".check"/"boards"
dest.mkdir(exist_ok=True,parents=True)
space=tempfile.TemporaryDirectory(prefix="board-test-",dir=dest)
os.environ["BENCHLAB_HOME"]=space.name

from PySide6.QtWidgets import QApplication,QMessageBox,QPushButton
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from lab.app import Window
from lab.style import STYLE
from lab.desk import Desk
from lab.target_ui import BoardDialog
from lab.targets import BOARDS
from lab.target_tools import missing
from lab.pipeline import materialise
from lab.io_plan import apply
from lab.config import HOME
from lab.workspace import read_json
from lab.hardware import Probe

q=argparse.ArgumentParser()
q.add_argument("--full",action="store_true")
opts=q.parse_args()
app=QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
errors=[]
def bad(t,v,b):
    traceback.print_exception(t,v,b)
    errors.append(str(v))
sys.excepthook=bad
def forbidden(*a):
    errors.append("unexpected dialog or device operation")
QMessageBox.information=QMessageBox.warning=QMessageBox.critical=forbidden
Probe.cli=forbidden
Window.refresh_devices=lambda x:x.show_devices(dict(ports=[],stlink=[],cams=[]))


def flush(ms=40):
    app.processEvents();time.sleep(ms/1000);app.processEvents()
    assert not errors,errors


def capture(w,name):
    flush()
    assert w.grab().save(str(dest/(name+".png")))


def click(btn):
    assert btn.isVisible() and btn.isEnabled(),btn.text()
    QTest.mouseClick(btn,Qt.LeftButton)
    flush(20)


def open_hidden(w):
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    flush()


hub=Desk()
hub.resize(1450,910)
open_hidden(hub)
capture(hub,"home")
dlg=BoardDialog(hub,"mega")
open_hidden(dlg)
dlg.volts.setCurrentIndex(2)
dlg.count.setValue(14)
assert dlg.buttons["uno"].reasons and not dlg.buttons["mega"].reasons
capture(dlg,"compare")
dlg.resize(750,545)
capture(dlg,"narrow")
dlg.resize(945,760)
dlg.volts.setCurrentIndex(0);dlg.count.setValue(0)
click(dlg.knob)
assert {key for key,tag in dlg.buttons.items() if not tag.reasons}=={"uno","mega","pico"}
dlg.count.setValue(10)
assert dlg.buttons["uno"].reasons and not dlg.buttons["pico"].reasons
click(dlg.knob)
dlg.count.setValue(1)
for b in BOARDS.values():
    click(dlg.buttons[b.key])
    assert dlg.selection==b.key
    assert b.pwm in dlg.pins.text() and b.sda in dlg.pins.text()
    if opts.full:
        assert not missing(b),(b.key,missing(b))
        click(dlg.test_btn)
        deadline=time.monotonic()+300
        while dlg.running() and time.monotonic()<deadline:flush(60)
        flush()
        assert not dlg.running() and "编译与回放通过" in dlg.results[b.key],dlg.results
        capture(dlg,"verified-"+b.key)
dlg.reject();flush()

projects={}
for key,b in BOARDS.items():
    info=dict(title="数字接口联调 · "+b.short,goal="对比输入消抖、指示与状态输出。",equipment="无")
    p=materialise(info,dict(name=b.short,target=key,reason=b.fit),HOME)
    spec=dict(inputs=[dict(id=f"K{i+1}",kind="oc" if i<2 else "button",label=f"输入 {i+1:02}",ms=30)
                      for i in range(b.maximum-int(b.pwm in b.pins))],leds=[dict(id="L",label="运行",color="green")],
              oled=True,servo=dict(id="AX",label="驱动"))
    apply(p,spec)
    projects[key]=p
for code,key,n in (("analog","pico",0),("mixed","mega",15)):
    p=materialise(dict(title="模拟采样 · "+key,goal="验收旋钮与面板",equipment="B10K"),
                  dict(name="采样",target=key),HOME)
    apply(p,dict(pot=dict(label="调节"),inputs=[dict(id=f"B{i}",label=f"触点{i}",kind="button") for i in range(n)],
                 leds=[dict(id="Y",label="输出")],servo=dict(id="A",label="位置"),oled=True))
    projects[code]=p
# A brief unplug and a delayed sample must survive editing. An invalid
# interval must not be silently truncated or replaced with a total blackout.
from lab.io_trial_ui import Inputs
from lab.io_plan import confirm_io
schedules=dict(outages=[[150,320]],skips=[[80,20],[350,50]])
trial=dict(name="旋钮与时钟",display=dict(nacks=2),steps=[[0,400,"",{},1050]],**schedules)
editor=Inputs(hub,confirm_io(projects["analog"],complete=False).spec,trial)
open_hidden(editor)
assert not editor.offline.isChecked()
editor.table.item(0,0).setText("300")
click(editor.run_btn)
assert editor.error.isVisible() and editor.isVisible()
editor.table.item(0,0).setText("400")
editor.error.hide()
capture(editor,"trial")
click(editor.run_btn)
assert editor.events==schedules and editor.rows==[[400,"",1050]]
hub.projects();hub.detail(projects["pico"])
capture(hub,"project")
hub.engine_for(projects["pico"])
flush()
x=hub.engine
for key in ("pico","uno","mega","c3","f103","analog","mixed","pico"):
    target=projects[key]
    x.populate(target.name);flush()
    s=x.studio
    assert s and not x.diagram_error,x.diagram_error
    assert x.usb_build==(key!="f103")
    for v,variant in enumerate(("bb","pcb")):
        click(s.variants.opts[v]);assert s.v==variant
        for tab in range(3):
            click(s.sections.opts[tab])
            if tab==0:
                seen=set()
                for i in range(2):
                    click(s.angle_opt.opts[i]);capture(hub,f"{key}-{variant}-layout{i}")
                    seen.update(j for _,k,j,_ in s.exterior.hits if k=="mod")
                assert seen==set(s.m.modules),set(s.m.modules)-seen
            if tab==1:
                for i in range(3):
                    click(s.map_types.opts[i]);capture(hub,f"{key}-{variant}-map{i}")
                    if i==0:
                        seen={j for _,k,j,_ in s.network.hits if k=="mod"}
                        assert seen==set(s.m.modules),set(s.m.modules)-seen
            if tab==2:
                for index in s.m.active(variant):
                    s.open_wire(index);assert s.selected==index
                capture(hub,f"{key}-{variant}-step")
    for tab in (5,6):
        click(x.tabs[tab])
        if tab==5 and key!="f103":
            click(x.package_btn)
            assert "验证" in x.flash_log.text() and not (target/"exports").exists()
        if key!="f103":
            assert not any(b.isVisible() and b.text().strip() in ("编译并烧录","读心跳","读取目标")
                           for b in x.findChildren(QPushButton))
        capture(hub,f"{key}-tab{tab}")
    print("UI OK",key,flush=True)
hub.close();flush()
print("BOARD UI PASS")
