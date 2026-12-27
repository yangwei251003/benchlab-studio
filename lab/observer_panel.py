"""Passive, time-indexed close-up of a team. No task objects or write operations."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame,QGridLayout,QVBoxLayout,QPushButton,QSizePolicy
from .style import label,row,button
from .team_store import ROLES,NAMES,ACTIVE,SECTIONS
from . import workshop_art as art


STYLE="""
QFrame#crewPanel{background:#122a40;border:1px solid #25405f;border-radius:17px}
QFrame#crewPanel QLabel{color:#dcebf5;font-size:13px;background:transparent}
QFrame#crewPanel QLabel#crewHeading{font-size:17px;font-weight:700;color:#f6f9ff}
QFrame#crewPanel QLabel#crewSub{color:#96b4ce;font-size:12px}
QFrame#crewPanel QLabel#crewSelected{font-size:16px;font-weight:700;color:#82ebcd}
QFrame#crewPanel QPushButton#crewFace{padding:0;border:0;min-height:66px;max-height:66px}
QFrame#crewPanel QPushButton#jumpEvent{min-height:48px;max-height:48px;text-align:left;padding:6px 10px;border:1px solid #2f4c67;
background:#19364e;color:#d8eaf6;font-size:12px;border-radius:9px}
QFrame#crewPanel QPushButton#jumpEvent:hover,QFrame#crewPanel QPushButton#jumpEvent:focus{
background:#28516a;border-color:#88e9d0;color:white}
QFrame#crewPanel QPushButton#jumpEvent:pressed{background:#146e64}
"""


class Portrait(QPushButton):
    def __init__(self,key):
        super().__init__()
        self.key=key
        self.setObjectName("crewFace")
        self.phase="idle"
        self.setFixedHeight(66)
        self.setMinimumWidth(116)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(NAMES[key]+"  "+ROLES[key])
        self.setCheckable(True)
        self.setAutoDefault(False)

    def paintEvent(self,event):
        k=self.key
        light=art.PALETTE[k][2]
        phase=self.phase
        issue=phase in ("failed","blocked","repairing")
        ok=phase in ("accepted","completed")
        accent=art.accent_for(phase,light)
        p=QPainter(self)
        try:
            p.setRenderHints(QPainter.Antialiasing|QPainter.TextAntialiasing)
            hover=self.underMouse() or self.hasFocus()
            fill="#294561" if hover else "#1b354e"
            border=light if hover else "#2a4560"
            if self.isChecked():
                art.box(p,1,1,self.width()-2,self.height()-2,12,art.alpha(light,45),light,1.6)
            else:art.box(p,1,1,self.width()-2,self.height()-2,12,fill,border,1.2)
            p.save()
            p.translate(32,37)
            p.scale(.4,.4)
            art.head(p,k,0,phase in ACTIVE,0,0,ok,issue,True)
            p.restore()
            art.text(p,61,9,self.width()-67,23,NAMES[k],light,15,True,False,Qt.AlignLeft|Qt.AlignVCenter)
            art.disk(p,65,45,3.3,3.3,accent)
            art.text(p,73,33,self.width()-75,23,art.PHASE.get(phase,"待命"),"#dbebf6",12,False,False,Qt.AlignLeft|Qt.AlignVCenter)
        finally:p.end()


def shorten(text,n):
    clean=" ".join(text.split())
    return clean if len(clean)<=n else clean[:n-1]+"…"


class Roster(QFrame):
    """Receives only the view's snapshots. Choosing a card positions the viewer."""
    def __init__(self,watch):
        super().__init__()
        from .observer import ORDER
        self.setObjectName("crewPanel")
        self.setFixedWidth(322)
        self.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Ignored)
        self.setStyleSheet(STYLE)
        self.watch=watch
        self.cache=None
        self.faces={}
        self.events=[]
        l=QVBoxLayout(self);l.setContentsMargins(15,16,15,14);l.setSpacing(10)
        self.total=label("","crewSub")
        l.addLayout(row(label("工位速览","crewHeading"),None,self.total))
        cards=QGridLayout();cards.setSpacing(7)
        for i,k in enumerate(ORDER):
            b=Portrait(k)
            b.clicked.connect(lambda checked=False,key=k:self.choose(key))
            self.faces[k]=b
            cards.addWidget(b,i//2,i%2)
        l.addLayout(cards)
        l.addSpacing(5)
        self.name=label("","crewSelected")
        self.time=label("","crewSub")
        l.addLayout(row(self.name,None,self.time,gap=2))
        self.duty=label("","",True)
        self.duty.setTextFormat(Qt.PlainText)
        self.duty.setFixedHeight(78);self.duty.setAlignment(Qt.AlignLeft|Qt.AlignTop)
        l.addWidget(self.duty)
        l.addLayout(row(label("最近交接","crewHeading"),None,label("点击回到这个时刻","crewSub")))
        self.hint=label("还没收到任务。先来认识一下团队。","crewSub",True)
        l.addWidget(self.hint)
        for i in range(4):
            b=button("",lambda num=i:self.jump(num),"jumpEvent")
            b.setMinimumWidth(50);b.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            b.setAutoDefault(False);b.setFixedHeight(62)
            b.hide()
            self.events.append(b)
            l.addWidget(b)
        l.addStretch()
        l.addWidget(label("只读观察   /   查看不会打断团队","crewSub"))
        watch.updated.connect(self.refresh)

    def showEvent(self,event):
        super().showEvent(event)
        self.cache=None;self.refresh()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"cache"):self.refresh()

    def choose(self,key):
        self.cache=None
        self.watch.room.choose(key)

    def jump(self,i):
        b=self.events[i]
        ms=b.property("storyTime")
        if ms is not None:self.watch.seek(ms)

    def refresh(self):
        if not self.isVisible():return
        from .observer import DESCRIPTION,clock
        v=self.watch
        items=v.view_events
        cur=v.inspecting or v.room.selected or "lead"
        tip=v.view_roles.get(cur,{})
        when=v.cursor if v.cursor is not None else v.end
        latest=tip.get("ms")
        self.time.setText(("刚更新" if when-latest<1000 else clock(when-latest)+" 前更新") if latest is not None else "待命")
        # Make time scrubbing cheap. Repaint the roster only on an actual role or event change.
        rows=max(1,min(4,(self.height()-480)//72))
        token=(cur,len(items),v.data.get("started"),rows)
        if self.cache==token:return
        self.cache=token
        approved=set()
        for item in items:
            if item["kind"]=="approve":approved.add(item["section"])
            if item["kind"]=="return":approved.discard(item["section"])
        self.total.setText(f"已审签  {len(approved)} / {len(SECTIONS)}")
        for k,btn in self.faces.items():
            item=v.view_roles.get(k,{})
            btn.phase=item.get("phase","idle")
            btn.setAccessibleDescription(art.PHASE.get(btn.phase,"空闲"))
            btn.setToolTip(ROLES[k]+"  ·  "+item.get("note",DESCRIPTION[k]))
            btn.setChecked(k==cur);btn.update()
        self.name.setText(NAMES[cur]+"   /   "+ROLES[cur])
        log=[e for e in reversed(items) if e["kind"]!="turn" and cur in (e["role"],e.get("to"))]
        assignment=next((e["note"] for e in log if e.get("to")==cur and e["kind"]=="dispatch"),DESCRIPTION[cur])
        self.duty.setText(shorten(assignment,74))
        self.duty.setToolTip(assignment)
        self.hint.setVisible(not log)
        for i,b in enumerate(self.events):
            shown=i<min(rows,len(log))
            b.setVisible(shown)
            if not shown:continue
            e=log[i]
            actor=NAMES[e["role"]]
            if e.get("to"):actor+="  →  "+NAMES[e["to"]]
            b.setProperty("storyTime",e["ms"])
            metrics=b.fontMetrics()
            note=metrics.elidedText(" ".join(e["note"].split()),Qt.ElideRight,252)
            b.setText(clock(e["ms"])+"     "+actor+"\n"+note.replace("&","&&"))
            b.setToolTip(e["note"])
