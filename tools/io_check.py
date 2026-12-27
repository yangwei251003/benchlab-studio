"""Real Qt controls, mixed I/O carrier, cross-compiler and emulator. Never opens USB or AI."""
from pathlib import Path
import os
import sys
import json
import tempfile
import traceback
import time

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
(BASE/".check").mkdir(exist_ok=True)
space=tempfile.TemporaryDirectory(prefix="io-check ",dir=BASE/".check")
os.environ["BENCHLAB_HOME"]=space.name
dest=BASE/".check/io-check"
dest.mkdir(exist_ok=True)
from PySide6.QtWidgets import QApplication,QMessageBox,QLineEdit,QPushButton
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from lab.config import HOME
from lab.desk import Desk
from lab.app import Window
from lab.style import STYLE
from lab.pipeline import materialise,run_pipeline
from lab.review import overview
from lab.workspace import Workspace,read_json
from lab.io_plan import apply
from lab.editor import accessible
from lab.book import make_book

app=QApplication([]);app.setStyle("Fusion");app.setStyleSheet(STYLE)
errors=[]
def error(t,v,b):
    traceback.print_exception(t,v,b);errors.append(str(v))
sys.excepthook=error
def reject(*a):
    errors.append("unexpected dialog "+str(a[1:3]))
QMessageBox.warning=QMessageBox.critical=QMessageBox.information=reject
Window.refresh_devices=lambda w:w.show_devices(dict(ports=[],stlink=[],cams=[]))


def flush(n=42):
    QTest.qWait(n);app.processEvents()
    assert not errors,errors


def wait(x):
    limit=time.monotonic()+150
    while x.busy:
        app.processEvents()
        time.sleep(.02)
        assert time.monotonic()<limit
    flush()


def click(b):
    assert b.isEnabled() and b.isVisible(),b.text()
    QTest.mouseClick(b,Qt.LeftButton)
    flush()


def capture(name):
    flush()
    assert win.grab().save(str(dest/(name+".png")))


win=Desk()
win.setAttribute(Qt.WA_DontShowOnScreen)
win.resize(1440,900);win.show()
p=materialise(dict(title="光学快门校准",goal="分别检查有光、闭锁和掉线时的输出。",equipment="STM32F103C8T6"),dict(name="快门",target="f103"),HOME)
win.projects();win.detail(p);win.engine_for(p)
flush()
x=win.engine
assert x.progress_panel and not x.studio
capture("empty")
w=x.ws
spec=dict(inputs=[dict(id="LIGHT",label="曝光",kind="oc",active="high",ms=20,pin="PB10"),
                  dict(id="HOLD",label="闭锁",kind="contact",ms=40)],
          servo=dict(id="LENS",label="调节"),oled=True,states={"0":"等待","1":"校准"})
w.tool(dict(action="io_plan",content=json.dumps(spec)))
w.write_file("firmware/logic.c",'''#include "io.h"
void control(uint32_t ms,uint32_t in,Output *out){
    (void)ms;
    out->state=!!(in&IN_LIGHT) && !(in&IN_HOLD);
    out->servo_us=out->state?1700:0;
    io_line(out,0,out->state?"OPEN":"BLOCK");
}''')
w.write_file("scenarios.json",json.dumps([
    dict(name="曝光",steps=[[120,"",{"servo":0}],[1250,"LIGHT",{"servo":1700,"text":"OPEN"}]]),
    dict(name="遮挡",steps=[[200,"LIGHT",{"servo":1700}],[220,"LIGHT HOLD",{"servo":0,"text":"BLOCK"}]])]))
flush(380)
assert x.studio and x.studio.replay and "scenarios.json" in accessible(w)
s=x.studio
click(s.sections.opts[4]);assert not s.replay.runs
click(s.next);wait(x)
assert overview(p)["verified"]==5 and len(s.replay.runs)==2
from lab.io_report import export_report
report=export_report(p)
view=report.read_text(encoding="utf8")
assert "<!--PAYLOAD-->" not in view and "data:image/png;base64," in view
assert "光学快门校准" in view and "inventory.json" not in view and str(p) not in view
s.replay.cases.setCurrentIndex(1);flush()
click(s.replay.next);assert s.replay.slider.value()==20
click(s.replay.prev);assert s.replay.slider.value()==0
click(s.replay.play);flush(140)
assert s.replay.slider.value()>0
click(s.sections.opts[0]);assert not s.replay.timer.isActive()
click(s.sections.opts[4])
from lab.io_trial_ui import Inputs
e=Inputs(s.replay,s.replay.d,s.replay.run)
e.setAttribute(Qt.WA_DontShowOnScreen);e.show();flush()
e.duplicate();e.remove();e.add()
e.table.item(1,0).setText("17")
click(e.run_btn);assert "10 ms" in e.error.text()
e.table.item(1,0).setText("240")
e.table.item(1,1).setCheckState(Qt.Checked)
e.offline.setChecked(True);click(e.run_btn)
before=(p/"build/receipt.json").read_bytes()
s.replay.try_case(e.rows,e.offline.isChecked());wait(x)
assert s.replay.run["trial"] and s.replay.run["display"]["nacks"]
assert s.replay.run["frames"][26][5]==1700
assert before==(p/"build/receipt.json").read_bytes() and overview(p)["valid"]
capture("what-if")
click(s.sections.opts[0]);click(s.sections.opts[4]);assert len(s.replay.runs)==2
for v,variant in enumerate(("bb","pcb")):
    click(s.variants.opts[v]);assert s.v==variant
    for tab in range(5):
        click(s.sections.opts[tab])
        assert s.views.currentIndex()==tab
        if tab==0:
            ids=set()
            for i in (0,1):
                click(s.angle_opt.opts[i]);capture(variant+"-exterior"+str(i))
                ids.update(j for _,k,j,_ in s.exterior.hits if k=="mod")
            assert ids==set(s.m.modules),set(s.m.modules)-ids
        if tab==1:
            for i in (0,1,2):
                click(s.map_types.opts[i]);capture(variant+"-wiring"+str(i))
                if i==0:
                    assert {j for _,k,j,_ in s.network.hits if k=="mod"}==set(s.m.modules)
        if tab==2:
            for idx in s.m.active(variant):
                s.open_wire(idx);app.processEvents()
                assert s.selected==idx
            capture(variant+"-step")
        if tab==4:
            s.replay.slider.setValue(90)
            capture(variant+"-trace")
    make_book(s.m,variant,dest=dest/(variant+".pdf"))
for width,height in ((1150,700),(1366,768),(1600,925)):
    win.resize(width,height);flush()
    for tab in range(5):
        s.page(tab);flush()
        assert s.views.currentIndex()==tab
        capture(str(width)+"-"+str(tab))
x.tab(5);flush();assert x.io_test.isVisible()
x.tab(6);flush();assert not x.bind_btn.isVisible()
x.tab(0);s.page(4);flush()
assert win.leave_engine()
win.detail(p);flush()
search=next(e for e in win.findChildren(QLineEdit) if e.isVisible() and e.accessibleName()=="搜索验证场景")
play=next(e for e in win.findChildren(QPushButton) if e.isVisible() and e.text()=="查看场景回放")
search.setText("无匹配");assert not play.isEnabled()
search.setText("遮挡");click(play)
x=win.engine;w=x.ws;s=x.studio
assert s.views.currentIndex()==4 and s.replay.cases.currentIndex()==1
s.replay.cases.setCurrentIndex(0)
s.replay.slider.setValue(94)
assert s.replay.chart.pixels.at(94)
s.replay.slider.setValue(0)
assert s.replay.chart.pixels.at(0) is None
w.write_file("firmware/logic.c",(p/"firmware/logic.c").read_text(encoding="utf8")+"\n")
flush()
assert not s.replay.runs
assert win.leave_engine()
win.close();flush()
# Read pixels from the two full carrier drawings instead of trusting only the BOM.
from PySide6.QtGui import QImage,QPainter
from lab.io_plan import lamp_color
from lab.assembly import Model
from lab.canvas import Exterior,init_painter
ports=dict(inputs=[dict(id="TEST",label="操作键",kind="button")],oled=True,
           leds=[dict(id="SIG"+str(k),label="显示"+str(k),color=c)
                 for k,c in enumerate(("green","red","yellow","green"))],
           hx711=dict(label="应变",spec="四线全桥",price=[10,20]))
sample=materialise(dict(title="指示与测量",goal="颜色一致"),dict(name="采集",target="f103"),HOME)
apply(sample,ports)
for variant in ("bb","pcb"):
    view=Exterior(Model(sample));view.v=variant;view.angle="detail";view.load()
    im=QImage(view.cw,view.ch,QImage.Format_RGB32);im.fill(Qt.white)
    painter=QPainter(im)
    try:
        init_painter(painter);view.hits=[];view.scene(painter)
    finally:painter.end()
    for led in ports["leds"]:
        centers=[box.center().toPoint() for box,kind,key,_ in view.hits if kind=="mod" and key==led["id"]]
        assert any(im.pixelColor(point).name()==lamp_color(led) for point in centers),(variant,led)
    pins=[k for box,kind,k,_ in view.hits if kind=="mod" and box.center().y()<122]
    assert pins.count("HX711")==2 and pins.count("display")==2 and all(x["id"] in pins for x in ports["leds"])
    view.close()
print("PASS carrier RGB readback, USB, display and bridge terminal markers")
space.cleanup()
print("PASS: open instrument, real compile and trace, invalidation, dual drawings, PDF and three resolutions")
