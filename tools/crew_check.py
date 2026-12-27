"""Full offline Qt exercise. Only model replies are substituted. No probes, camera or account."""
from pathlib import Path
import os
import shutil
import sys
import json
import tempfile
import time
import threading
import traceback

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
(BASE/".check").mkdir(exist_ok=True)
home=tempfile.TemporaryDirectory(prefix="协作工作台 ",dir=BASE/".check")
os.environ["BENCHLAB_HOME"]=home.name
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QPushButton,QTableWidget,QComboBox,QMessageBox,QListWidget
from lab.style import STYLE
from lab import desk,team,style
from lab.evidence import check
from lab.team_store import state_for, TEAM
from lab.workshop_art import STATIONS
from lab.observer import frame_at
from tools.crew_stub import Offline

dest=BASE/("docs/images" if "--publish-docs" in sys.argv else ".check/crew")
dest.mkdir(parents=True,exist_ok=True)
app=QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
errors=[]
def failure(t,v,b):
    traceback.print_exception(t,v,b)
    errors.append(str(v))
sys.excepthook=failure
def reject(*a):
    raise AssertionError("Unexpected dialog "+str(a[1:3]))
QMessageBox.warning=QMessageBox.critical=QMessageBox.information=reject

proposal=threading.Event()
answers=threading.Event()
release=threading.Event()
plan_ready=threading.Event()
class Intake:
    quota="离线测试"
    def __init__(self):self.tid=None
    def connect(self):return ["local-test"]
    def close(self):pass
    def interrupt(self):answers.set()
    def chat(self,project,model,prompt,history,attachment,tool,notify,**kw):
        assert model=="local-test" and not attachment
        def send(action,data):return tool(dict(action=action,content=json.dumps(data,ensure_ascii=False)))
        send("brief",dict(goal="稳态滤波验证，稳定三拍点亮",equipment="STM32F103C8T6 和按键",level="进阶",budget="90"))
        options=[dict(name=k,level="进阶",detail="常开触点反馈，先做台架验证",risk="无实物证据",target="f103",estimate="待核价")
                 for k in ["稳态滤波台","多通道对照"]]
        send("propose",options)
        proposal.set()
        assert answers.wait(15)
        return "请选择方向。"

class Barrier(Offline):
    def channel(self,k):
        worker=super().channel(k)
        process=worker.chat
        def delayed(*a,**kw):
            actions=kw["schema"]["inputSchema"]["properties"]["action"]["enum"]
            if k=="lead" and "分派不同重点" in a[2]:assert plan_ready.wait(45)
            if k!="lead" and "assess" not in actions:assert release.wait(70)
            return process(*a,**kw)
        worker.chat=delayed
        return worker

link=Barrier(broken=True)
desk.Codex=Intake
team.Link=lambda:link

def flush(ms=50):
    QTest.qWait(ms);app.processEvents()
    assert not errors,errors

def until(fn,limit=120):
    end=time.monotonic()+limit
    while not fn():
        flush(25)
        if time.monotonic()>end:raise TimeoutError("Timeout "+str(w.alert.text()))
    flush()

def click(b):
    assert b.isVisible() and b.isEnabled(),b.text()
    QTest.mouseClick(b,Qt.LeftButton);flush()

def shot(w,name):
    flush(80)
    assert w.grab().save(str(dest/(name+".png")))

def observe(v):
    view=v.watch
    r=view.room
    assert view.isVisible() and not r.zoom
    for i,key in enumerate(("lead","code","qa","stress","docs","rig"),1):
        QTest.keyClick(r,getattr(Qt,"Key_"+str(i)));flush()
        assert r.selected==key and view.inspecting==key
    s,x,y=r.transform
    u,t=STATIONS["code"]
    pt=QPoint(round(x+s*u),round(y+s*t))
    QTest.mouseClick(r,Qt.LeftButton,Qt.NoModifier,pt);flush()
    assert r.selected=="code"
    QTest.mouseDClick(r,Qt.LeftButton,Qt.NoModifier,pt);flush()
    assert r.zoom
    click(view.sun);click(view.rain)
    assert r.day and r.rain
    click(view.motion);assert not r.timer.isActive()
    QTest.keyClick(r,Qt.Key_Escape);flush()
    assert not r.zoom
    click(view.motion);click(view.rain);click(view.sun)
    QTest.keyClick(r,Qt.Key_Space);flush(300)
    assert r.zoom
    click(view.near)
    click(view.sun);click(view.rain)
    click(view.big)
    window=w.screens[-1][0]
    assert window.view.sun.text()=="夜景" and window.view.rain.isChecked() and window.view.room.rain
    assert window.isVisible()
    window.showNormal();window.resize(1440,818);flush()
    assert window.roster.isVisible()
    assert min(b.height() for b in window.roster.faces.values())>=62
    click(window.roster.faces["stress"])
    assert window.view.room.selected=="stress" and window.roster.faces["stress"].isChecked()
    click(window.roster.events[0])
    assert window.view.cursor is not None and "小飙" in window.roster.name.text()
    click(window.view.panel);assert not window.roster.isVisible()
    click(window.view.panel);assert window.roster.isVisible()
    window.resize(980,620);flush();assert not window.roster.isVisible()
    window.close();flush()
    assert not w.screens

def main():
    w.nav["team"].click();flush()
    assert w.screen=="team" and not w.team_view.folder
    click(w.new_btn)
    w.entry.setPlainText("请做一个完整的触点滤波课程设计")
    w.mode.button(w.mode_keys.index("project")).setChecked(True)
    w.ai.setChecked(True)
    click(w.send)
    until(lambda:proposal.is_set() and w.area.isEnabled() and w.screen=="conversation")
    assert w.working and not w.team_buttons[0].isEnabled()
    answers.set()
    until(lambda:not w.working)
    click(w.team_buttons[0])
    until(lambda:w.screen=="team" and w.team_view.goals.isVisible())
    v=w.team_view
    assert "草案" in v.goals.text() and not any(b.isEnabled() for b in v.steps.values())
    click(v.goals)
    target=v.viewer
    assert len(target.goals)==3 and "待主理人审核" in target.state.text()
    plan_ready.set()
    until(lambda:w.screen=="team" and w.team_view.steps["plan"].isEnabled() and
          all(w.team_view.data["roles"].get(k,{}).get("phase")=="working" for k in ("code","qa","stress","docs")))
    v=w.team_view;p=v.folder
    assert "已纳入设计" in target.state.text() and "验收目标" in v.goals.text()
    target.close();flush();assert not w.previews
    assert w.team_busy(p)
    assert not any(b.isEnabled() for k,b in v.steps.items() if k!="plan")
    shot(w,"team")
    before=(p/TEAM/"journal.json").read_bytes()
    observe(v)
    click(v.steps["plan"])
    q=v.viewer
    assert q in w.previews and not q.historical
    mapview=q.tabs.widget(0)
    for i in [1,0]:
        mapview.variant.setCurrentIndex(i)
        for m in range(5):
            mapview.modes.setCurrentIndex(m);flush()
    q.tabs.setCurrentIndex(1);flush()
    assert q.tabs.currentWidget().findChild(QTableWidget).rowCount()>4
    q.follow(dict(cards={"plan":dict(v.data["cards"]["plan"],approved=False)}))
    assert q.historical and "已退回" in q.notice.text()
    q.close();flush()
    assert not w.previews
    click(v.buttons[1]);assert not v.watch.room.timer.isActive()
    click(v.buttons[2]);assert v.entries.count()
    assert not v.replay_out.isEnabled()
    click(v.jump);assert v.mode==0 and v.watch.cursor is not None
    click(v.watch.back);assert v.watch.cursor is None
    w.resize(990,660);flush()
    assert v.watch.slider.isVisible() and v.watch.slider.width()>=80
    assert v.watch.big.mapTo(w,v.watch.big.rect().topRight()).x()<=w.width()
    w.resize(1350,848);flush()
    assert before==(p/TEAM/"journal.json").read_bytes() and not link.cancelled.is_set()
    click(w.nav["projects"]);assert w.team_busy(p)
    release.set()
    until(lambda:not w.team_busy(),210)
    assert check(p)[0],w.team_job.error
    w.nav["team"].click();flush()
    v=w.team_view
    assert not v.warning and all(b.isEnabled() for b in v.steps.values())
    assert state_for(p)["status"]=="completed" and link.counts["code"]==2
    menu=v.watch.chapters
    for name,who in (("并行开工",""),("退回","code"),("验收完成","lead")):
        index=next(i for i in range(menu.count()) if name in menu.itemText(i))
        ms=menu.itemData(index)[0]
        menu.activated.emit(index);flush()
        assert v.watch.cursor==ms and v.watch.room.selected==who
    click(v.watch.back)
    assert link.counts["stress"]==link.counts["qa"]==link.counts["docs"]==1
    for key,btn in v.steps.items():
        click(btn)
        assert v.viewer.isVisible() and v.viewer.tabs.count()>=1,key
        v.viewer.close();flush()
    click(v.buttons[2]);v.filter.setCurrentIndex(v.filter.findData("code"));flush()
    assert v.entries.count() and "退回" in " ".join(v.entries.item(i).text() for i in range(v.entries.count()))
    opened=[]
    style.open_path=opened.append
    record=(p/TEAM/"journal.json").read_bytes()
    click(v.replay_out)
    until(lambda:not w.working,100)
    assert opened==[p/"exports"],w.alert.text()
    story=next(opened[0].glob("*.html")).read_text(encoding="utf8")
    assert all(s in story for s in ('"events":[','"station":{',"data:image/","离线回看"))
    assert all(s not in story for s in ("<!--STORY-->","local-test",p.name+"\\\\",home.name,"稳态滤波","请做一个"))
    assert record==(p/TEAM/"journal.json").read_bytes()
    click(v.jump)
    assert v.watch.view_roles==frame_at(v.data,v.watch.cursor)[0]
    v.watch.seek(1)
    v.watch.speed.setCurrentIndex(3)
    click(v.watch.go);flush(130)
    assert v.watch.cursor>1
    click(v.watch.back);assert v.watch.cursor is None
    assert check(p)[0]
    # Visiting an older project must not show the most recent task's sign-offs.
    other=p.parent/"998"
    shutil.copytree(p,other,ignore=shutil.ignore_patterns("trial-*","lease","exports"))
    os.utime(other/TEAM/"journal.json",(1_600_000_000,1_600_000_000))
    for folder in (other,p):
        w.detail(folder);flush()
        w.nav["team"].click();flush()
        assert w.team_view.folder==folder and not w.team_view.warning
    fn=p/"使用说明.md";fn.write_text("修改后的说明",encoding="utf8")
    w.nav["team"].click();flush()
    assert w.team_view.warning
    print("CREW PASS | preview before final reply, early criteria, revocation, milestones, 4 workers, 2 boards, 7 gates, role focus, zoom, cinema, "
          "weather, replay, de-identified HTML, navigation, damaged firmware repaired, stale snapshot detected",flush=True)

w=desk.Desk();w.setAttribute(Qt.WA_DontShowOnScreen);w.resize(1350,848);w.show();flush()
try:main()
finally:
    answers.set();release.set();plan_ready.set()
    w.close();flush()
    if w.team_busy():until(lambda:not w.team_busy(),60)
    w.close();flush()
    home.cleanup()
