"""Black-box Qt interactions using synthetic data. No actual camera, account or probe."""
from pathlib import Path
import os
import sys
import tempfile
import time
import traceback
import json
import shutil

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
(BASE/".check").mkdir(exist_ok=True)
home=tempfile.TemporaryDirectory(prefix="新用户 空间 ",dir=BASE/".check")
os.environ["BENCHLAB_HOME"]=home.name
from PySide6.QtCore import Qt,QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QMessageBox,QPushButton
from lab.config import HOME,available,find_program
from lab.desk import Desk,Entry,CircuitEditor
from lab.app import Window
from lab.style import STYLE
from lab.intake import SUGGESTIONS
from lab.lesson import EXERCISES
from lab.review import overview
from lab.workspace import files
from lab.widgets import Chart

app=QApplication([]);app.setStyle("Fusion");app.setStyleSheet(STYLE)
errors=[]
def error(t,v,b):
    traceback.print_exception(t,v,b)
    errors.append(str(v))
sys.excepthook=error
def reject(*a):
    raise AssertionError(f"Unexpected dialog: {a[1:3]}")
QMessageBox.warning=QMessageBox.critical=QMessageBox.information=reject
Window.refresh_devices=lambda w:w.show_devices(dict(ports=[],stlink=[],cams=[]))
dest=BASE/("docs/images" if "--publish-docs" in sys.argv else ".check/desk")
dest.mkdir(parents=True,exist_ok=True)

def flush():
    QTest.qWait(60)
    app.processEvents()
    assert not errors,errors

def wait(w,timeout=150):
    until=time.monotonic()+timeout
    while w.working:
        app.processEvents()
        if time.monotonic()>until:raise TimeoutError(w.busy_text.text())
        time.sleep(.012)
    flush()

def shot(w,name):
    flush()
    assert w.grab().save(str(dest/(name+".png"))),name
    print("captured",name,w.width(),w.height(),flush=True)

def check_buttons(w):
    for b in w.body.findChildren(QPushButton):
        if b.isVisible():
            assert b.sizeHint().width()<=b.width()+9,(b.text(),b.width(),b.sizeHint())
            assert b.mapTo(w.body,b.rect().topRight()).x()<=w.body.width()+2,(b.text(),w.body.size())

def page():
    w=Desk();w.setAttribute(Qt.WA_DontShowOnScreen);w.resize(1360,824);w.show();flush()
    return w

def has_arm():
    try:return available("unicorn") and all(find_program("arm-none-eabi-"+tool) for tool in ("gcc","objcopy"))
    except ValueError:return False

def exercise(w):
    assert len(files())==2
    assert not list((HOME/"sessions").glob("*.json"))
    shot(w,"welcome")
    w.resize(1024,660);shot(w,"compact")
    check_buttons(w)
    w.resize(1360,824);flush()
    w.entry.setPlainText(EXERCISES[1]);QTest.keyClick(w.entry,Qt.Key_Return);flush()
    assert "159.15" in w.session.data["answer"]["value"]
    assert len(files())==2 and not list(HOME.rglob("*.elf"))
    chart=w.body.findChild(Chart);assert chart is not None
    QTest.mouseClick(chart,Qt.LeftButton,Qt.NoModifier,chart.rect().center());flush()
    assert 40<=chart.index<=55
    shot(w,"lesson")
    w.to_project();flush()
    assert w.fields["goal"].text()==EXERCISES[1]
    assert len(files())==2
    w.nav["history"].click();flush()
    assert w.screen=="history"
    w.new_btn.click();w.example(EXERCISES[4],"quick");flush()
    from PySide6.QtWidgets import QTableWidget
    assert w.body.findChild(QTableWidget).rowCount()==8
    shot(w,"logic")
    w.new_btn.click()
    w.entry.setPlainText("做个按键交通灯")
    w.send.click();flush()
    assert w.fields["level"].currentIndex()==0 and len(files())==2
    w.fields["level"].setCurrentIndex(2)
    w.fields["budget"].setText("90")
    w.fields["equipment"].setText("STM32F103C8、ST-Link、按键")
    w.compare.click();flush()
    assert len(w.pick_buttons)==2 and len(files())==2
    QTest.qWait(140)
    assert w.area.verticalScrollBar().value()>120, w.area.verticalScrollBar().value()
    shot(w,"options")
    from lab.spec import examples
    design=examples()["crossing"]
    editor=CircuitEditor(w,design);editor.setAttribute(Qt.WA_DontShowOnScreen);editor.show();flush()
    assert editor.form.data()==design
    editor.form.leds[0]["pin"].setCurrentText("PA0")
    editor.apply()
    assert "重复" in editor.warn.text()
    editor.form.leds[0]["pin"].setCurrentText("PB8")
    editor.form.states[1]["value"].setValue(900)
    editor.switch.click();flush()
    assert "PB8" in editor.source.toPlainText()
    editor.switch.click();flush()
    assert editor.form.data()["states"][1]["value"]==900
    editor.form.add_output();editor.form.minus(True)
    editor.form.add_state();editor.form.minus(False)
    shot(editor,"parameters")
    editor.apply();flush()
    assert editor.definition["outputs"][0]["pin"]=="PB8"
    editor=CircuitEditor(w,examples()["filter"])
    editor.form.c.setValue(220)
    assert "72.34" in editor.form.preview.text(),editor.form.preview.text()
    editor.apply();editor.close()
    print("PASS form editing / validation / JSON / RC preview",flush=True)
    w.project_name.setText("按键请求交通灯")
    w.pick_buttons[0].click();wait(w)
    p=HOME/"projects/003"
    assert w.active==p and len(files())==3
    state=overview(p)
    if has_arm():
        assert state["valid"],state.get("error")
        shot(w,"verified")
    else:
        assert not state["valid"] and state["error"],state
        shot(w,"recovery")
    from lab.editor import WorkspaceEditor
    w.resize(1024,660);flush()
    check_buttons(w)
    w.resize(1360,824);flush()
    d=WorkspaceEditor(w,p);d.setAttribute(Qt.WA_DontShowOnScreen);d.show();flush()
    original=d.code.toPlainText()
    previous_bytes=(p/"firmware/main.c").read_bytes()
    d.code.setPlainText(original+"\n#error verify_recovery\n")
    d.save_btn.click();flush()
    assert d.versions.count()==2
    d.versions.setCurrentIndex(1);d.compare.click();flush()
    assert "+#error" in d.code.toPlainText()
    shot(d,"revision")
    d.restore.click();d.save_btn.click();flush()
    assert (p/"firmware/main.c").read_bytes()==previous_bytes
    d.files.setCurrentText("firmware/pins.h");flush()
    assert d.code.isReadOnly()
    d.close();flush()
    if has_arm():assert overview(p)["valid"]
    print("PASS editor / compare / restore / protected headers",flush=True)
    w.engine_for(p,0,0);flush()
    assert w.engine.studio
    shot(w,"signal")
    w.engine.studio.page(1);flush();shot(w,"network")
    w.engine.studio.variant(1);w.engine.studio.page(2);shot(w,"wiring")
    assert w.engine.studio.items.count()==18
    w.engine.return_btn.click();flush()
    assert w.screen=="detail"
    w.new_chat();w.example(SUGGESTIONS[2],"project");flush()
    w.pick_buttons[0].click();wait(w)
    assert overview(w.active)["valid"]
    shot(w,"passive")
    w.engine_for(w.active,0,0);flush()
    assert w.engine.tabs[5].isHidden()
    w.engine.return_btn.click();flush()
    w.nav["projects"].click();shot(w,"library")
    w.nav["systems"].click();flush()
    w.edit_system(None);flush()
    w.system_title.setText("低压接口实验系统")
    w.system_notes.setPlainText("先分别核对控制时序与低通响应。尚未连接两个模块，联调前须复核信号、参考地与电平。")
    for key,role in [("003","控制与信号输出"),("004","示波器与低通测量")]:
        cb,v,f=w.system_inputs[key]
        cb.click();f.setText(role)
        if key=="004":v.setCurrentIndex(1)
    w.save_system(None);flush()
    assert len(w.active_system["members"])==2
    w.repeat_system.click();wait(w)
    if has_arm():
        from lab.coupling_ui import JointExperiment
        from lab import coupling
        trial=JointExperiment(w,HOME,w.active_system)
        trial.setAttribute(Qt.WA_DontShowOnScreen);trial.show();flush()
        assert trial.commit.isEnabled() and len(trial.rows)>800,trial.message.text()
        assert trial.result["source"]=="003.PB12"
        trial.range.setCurrentIndex(1);flush()
        assert 2.08<trial.rows[trial.slider.value()][2]<2.10
        QTest.mouseClick(trial.chart,Qt.LeftButton,Qt.NoModifier,trial.chart.rect().center());flush()
        assert trial.slider.value()>0
        shot(trial,"joint")
        trial.commit.click();flush()
        assert coupling.latest(HOME,w.active_system)[0]
        w.system_detail(w.active_system)
    shot(w,"systems")
    from unittest.mock import patch
    from pypdf import PdfReader
    opened=[]
    with patch("lab.system_ui.open_path",side_effect=opened.append):
        w.export_atlas.click();wait(w)
    assert len(opened)==1,w.alert.text()
    with PdfReader(opened[0]) as document:
        assert len(document.pages)>=30
        assert len(document.pages[0]["/Annots"])==5
        assert "低压接口实验系统" in document.pages[0].extract_text().replace(" ","")
        assert len(document.outline)>=7
    print("PASS two-variant PDF atlas / 4 chapters / navigation",flush=True)
    w.resize(1024,660);flush();check_buttons(w)
    w.resize(1360,824);flush()
    print("PASS systems and repeat verification",flush=True)
    w.nav["environment"].click();wait(w);shot(w,"environment")
    assert w.envrows
    print("PASS first use / quick / compare / control / RC / workspace / diagnostics",flush=True)
    return p

if __name__=="__main__":
    w=page()
    try:
        project=exercise(w)
        w.close();flush()
        w=page()
        assert len(files())==4
        from lab.systems import list_all
        assert len(list_all(HOME))==1
        w.detail(project);flush()
        w.history();flush()
        print("PASS reopen / persistent history",flush=True)
        from lab import systems,system_transfer
        from unittest.mock import patch
        original=systems.list_all(HOME)[0]
        group=systems.pack(HOME,original)
        w.nav["systems"].click();flush()
        w.resize(1024,660);flush();check_buttons(w)
        with patch("lab.system_ui.QFileDialog.getOpenFileName",return_value=(str(group/system_transfer.INDEX),"")):
            w.import_group_btn.click();wait(w)
        assert w.active_system["imported_ids"]=={"003":"005","004":"006"}
        assert len(files())==6 and len(systems.list_all(HOME))==2
        assert systems.inspect(HOME,w.active_system)["passed"]==0
        check_buttons(w)
        w.resize(1360,824);flush()
        shot(w,"group-import")
        print("PASS system handover / independent identifiers / pending evidence",flush=True)
        from lab.resistive import BRIDGE
        from PySide6.QtCore import QPoint
        w.new_btn.click();flush();w.example(BRIDGE,"quick");flush()
        network=w.network_panel
        QTest.mouseClick(network.map,Qt.LeftButton,Qt.NoModifier,QPoint(int(network.map.rail(1)),19))
        assert network.map.focus=="A"
        QTest.mouseClick(network.map,Qt.LeftButton,Qt.NoModifier,QPoint(100,86+40*4))
        assert network.branch.currentText()=="R5" and network.model["ohm"]==1400
        w.area.verticalScrollBar().setValue(max(0,network.mapTo(w.body,QPoint(0,0)).y()-272))
        shot(w,"bridge")
        w.resize(1024,660);flush();check_buttons(w)
        assert network.ohm.width()>=80
        network.branch.setCurrentIndex(2);network.ohm.setValue(500)
        network.repeat.click();flush()
        assert w.network_panel.model["branches"][-1][5]==0
        assert len(files())==6
        w.to_project();flush()
        assert not w.session.data.get("answer")
        w.fields["budget"].setText("60");w.fields["equipment"].setText("万用表")
        w.fields["level"].setCurrentIndex(1)
        w.refresh_choices();flush()
        assert [x["target"] for x in w.session.data["choices"]]==["study","study"]
        w.pick_buttons[1].click();wait(w)
        assert "改值对照" in (HOME/"projects/007/需求与验证.md").read_text(encoding="utf8")
        assert not overview(HOME/"projects/007")["valid"]
        print("PASS resistor bridge / branch / rebalance / study handoff",flush=True)
    finally:
        w.close();flush()
        app.sendPostedEvents(None,QEvent.DeferredDelete)
        home.cleanup()
