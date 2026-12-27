"""Passive live and historical view. Accepts immutable snapshots; no execution API."""
from __future__ import annotations

from bisect import bisect_right
from math import cos, sin, exp
import time

from PySide6.QtCore import Qt,QTimer,Signal,QPointF,QRectF,QSize
from PySide6.QtGui import QPainter,QPainterPath,QPixmap,QColor
from PySide6.QtWidgets import QWidget,QSizePolicy,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QSlider,QComboBox,QDialog

from . import workshop_art as a
from .team_store import ROLES,NAMES,WORKERS,ACTIVE,SECTIONS,END
from .style import label,button,row,box

DESCRIPTION={"lead":"拆解目标、分派任务，审签同一版本的成果。",
             "code":"只负责应用层逻辑和编译，保留共享驱动。",
             "qa":"先看接口和约定，独立推导正常结果。",
             "stress":"用异常时序、故障和极值主动寻找反例。",
             "docs":"把操作、预期和排错整理成可读的指南。",
             "rig":"本机软件台架。运行编译、回放、压力守卫和版本检查。"}
ORDER=("lead","code","qa","stress","docs","rig")


def clock(ms):
    n=max(0,int(ms)//1000)
    h,left=divmod(n,3600)
    m,s=divmod(left,60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m:02}:{s:02}"


def frame_at(data,ms):
    elapsed=data.get("elapsed",0)
    if ms>=elapsed:return data.get("roles",{}),data.get("events",[])
    events=[v for v in data.get("events",[]) if v["ms"]<=ms]
    roles={}
    for e in events:
        if e["kind"]!="turn":roles[e["role"]]=e
    return roles,events


def highlights(events):
    """Use actual handoffs. Never synthesize an event or infer success from elapsed time."""
    active=set()
    parallel=False
    for e in events:
        k=e.get("role")
        ms=e["ms"]
        phase,kind=e.get("phase"),e.get("kind")
        if kind=="turn":continue
        if k in WORKERS:
            if phase in ACTIVE:active.add(k)
            else:active.discard(k)
        key=e.get("section")
        if len(active)==len(WORKERS) and not parallel:
            parallel=True
            yield ms,"各工位并行开工",""
        if k=="qa" and kind=="message" and phase=="submitted" and not key:
            yield ms,"提交独立验收目标","qa"
        elif kind=="approve" and key in SECTIONS:
            yield ms,"审签 · "+SECTIONS[key],key if key in ROLES else "lead"
        elif kind=="return" and e.get("to") in ROLES:
            yield ms,"退回 · "+ROLES[e["to"]],e["to"]
        elif kind=="failure" and k in ROLES:
            yield ms,"发现问题 · "+ROLES[k],k
        elif kind=="finish" and phase in END:
            yield ms,{"completed":"软件验收完成","paused":"协作暂停","blocked":"等待处理"}[phase],"lead"


class Observatory(QWidget):
    inspect=Signal(str)
    zoomChanged=Signal(bool)
    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("观察室。点击查看工位，双击近看，数字 1 到 6 切换，空格缩放。")
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        self.setMinimumSize(400,220)
        self.roles={}
        self.cache=None
        self.art_cache=a.Pieces()
        self.past=None
        self.fly=[]
        self.flares={}
        self.hover=""
        self.selected=""
        self.pointer=QPointF(600,240)
        self.day=False
        self.rain=False
        self.zoom=False
        self.motion=True
        self.start=time.monotonic()
        self.pause_at=None
        self.cam=[1.,a.W/2,a.H/2]
        self.transform=(1.,0.,0.)
        self.timer=QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.update)
        self.reaction=""
        self.burst=None
        self.frametime=0

    def seconds(self):return (self.pause_at or time.monotonic())-self.start

    def animate(self,play):
        if play and not self.motion:
            self.start+=time.monotonic()-self.pause_at
            self.pause_at=None
        elif not play and self.motion:self.pause_at=time.monotonic()
        self.motion=play
        self.adjust()

    def adjust(self):
        if self.motion and self.isVisible():
            self.timer.setInterval(40 if self.selected or self.hover or self.fly or any(
                v.get("phase") in ACTIVE for v in self.roles.values()) else 70)
            self.timer.start()
        else:self.timer.stop()
        self.update()

    def feed(self,roles,events,*,reset=False):
        if reset:
            self.fly=[];self.flares={};self.burst=None
            self.past=0
        self.roles=roles
        last=events[-1]["id"] if events else 0
        if self.past is not None and last>self.past and self.motion:
            t=self.seconds()
            for e in [v for v in events if v["id"]>self.past][-14:]:
                if e.get("to") and e["kind"] in ("message","dispatch","return","submit","failure"):
                    self.fly.append((t+min(4,len(self.fly))*.12,e["role"],e["to"],e["kind"] in ("return","failure")))
                if e["kind"]=="approve":
                    self.flares[e["section"] if e["section"] in a.STATIONS else "lead"]=t
                if e["phase"]=="completed":self.burst=t
        if last< (self.past or 0):self.fly=[];self.flares={}
        self.past=last
        self.adjust()

    def toggle_zoom(self):
        self.zoom=not self.zoom
        if not self.selected:self.choose("lead")
        self.zoomChanged.emit(self.zoom)
        self.update()

    def hideEvent(self,e):self.timer.stop();super().hideEvent(e)
    def showEvent(self,e):super().showEvent(e);self.adjust()

    def coord(self,e):
        s,x,y=self.transform
        return QPointF((e.position().x()-x)/s,(e.position().y()-y)/s)

    def lane(self,pt):
        for k,(x,y) in a.STATIONS.items():
            if abs(x-pt.x())<158 and y-132<pt.y()<y+96:return k
        return ""

    def choose(self,key):
        if not key:
            self.selected=""
            self.inspect.emit("")
            self.update()
            return
        self.selected=key
        self.flares[key]=self.seconds()
        self.inspect.emit(key)
        self.adjust()

    def mouseMoveEvent(self,e):
        self.pointer=self.coord(e)
        k=self.lane(self.pointer)
        if k!=self.hover:
            self.hover=k
            self.setCursor(Qt.PointingHandCursor if k else Qt.ArrowCursor)
            self.inspect.emit(k or self.selected)
            self.adjust()
    def leaveEvent(self,e):
        self.hover="";self.inspect.emit(self.selected);self.adjust()
    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:
            key=self.lane(self.coord(e))
            if key:self.choose(key)
            elif self.zoom:self.toggle_zoom()
            else:self.selected="";self.inspect.emit("");self.update()
    def mouseDoubleClickEvent(self,e):
        if e.button()==Qt.LeftButton and self.lane(self.coord(e)):self.toggle_zoom()
    def keyPressEvent(self,e):
        if Qt.Key_1<=e.key()<=Qt.Key_6:self.choose(ORDER[e.key()-Qt.Key_1])
        elif e.key() in (Qt.Key_Left,Qt.Key_Right):
            i=ORDER.index(self.selected or "lead")
            self.choose(ORDER[(i+(1 if e.key()==Qt.Key_Right else -1))%6])
        elif e.key() in (Qt.Key_Space,Qt.Key_Return):self.toggle_zoom()
        elif e.key()==Qt.Key_Escape and self.zoom:self.toggle_zoom()
        else:super().keyPressEvent(e)

    def camera(self,p):
        x,y=a.STATIONS.get(self.selected,(600,360))
        z=1.88 if self.zoom else 1.
        tx=max(a.W/(2*z),min(a.W-a.W/(2*z),x))
        ty=max(a.H/(2*z),min(a.H-a.H/(2*z),y-30))
        for i,n in enumerate((z,tx,ty)):
            self.cam[i]+= (n-self.cam[i])*(.24 if self.motion else 1)
        s=min(self.width()/a.W,self.height()/a.H)*self.cam[0]
        x=self.width()/2-s*self.cam[1]; y=self.height()/2-s*self.cam[2]
        p.translate(x,y);p.scale(s,s);self.transform=(s,x,y)
        return s

    def paintEvent(self,e):
        begin=time.monotonic()
        p=QPainter(self)
        try:
            p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform|QPainter.TextAntialiasing)
            frame=QPainterPath()
            w=min(self.width(),self.height()*a.W/a.H)
            h=w*a.H/a.W
            frame.addRoundedRect(QRectF((self.width()-w)/2,(self.height()-h)/2,w,h),16,16)
            p.setClipPath(frame)
            self.camera(p)
            t=self.seconds()
            ratio=min(2.25,max(1.,round(w*self.devicePixelRatioF()/a.W*1.25,1)))
            key=(self.day,ratio)
            if not self.cache or self.cache[0]!=key:
                buf=QPixmap(int(ratio*a.W),int(ratio*a.H))
                buf.fill(Qt.transparent)
                q=QPainter(buf)
                try:
                    q.setRenderHint(QPainter.Antialiasing);q.scale(ratio,ratio)
                    a.room(q,self.day)
                finally:q.end()
                self.cache=(key,buf)
            p.drawPixmap(QRectF(0,0,a.W,a.H),self.cache[1],QRectF(self.cache[1].rect()))
            if self.rain:
                for i in range(96):
                    x=138+(i*179)%930;y=(t*(115+i%8*15)+79*i)%170
                    if (460<x<730 and y<80) or 342<x<414 or 718<x<803:continue
                    a.line(p,[(x,y),(x-3,y+7)],"#5be8faff",1.15)
            elif not self.day:
                for i,(x,y) in enumerate(((128,51),(252,29),(422,40),(750,90),(965,55),(1047,36))):
                    a.star(p,x,y,2+2*sin(2*t+i*2),"#fff4cd")
                u=(t%13)*.87
                if 0<u<1:
                    x=1051-173*u;y=10+u*72
                    a.line(p,[(x+22,y-9),(x,y)],"#88fffbc4",1.5);a.star(p,x,y,4,"#ffe89c")
            for k in a.STATIONS:
                phase=self.roles.get(k,{}).get("phase","idle")
                active=self.hover==k or (not self.hover and self.selected==k)
                look=(max(-1,min(1,(self.pointer.x()-a.STATIONS[k][0])/80)) if self.hover==k
                      else sin(.83*t+int(a.PALETTE[k][3])*3)*.35)
                dt=t-self.flares.get(k,-5)
                pulse=max(0,sin(dt*3.3)) if 0<dt<.95 and self.motion else 0
                a.person(p,k,t,phase,pulse,active,look,self.art_cache)
            self.fly=[f for f in self.fly if t-f[0]<1.25]
            for start,key,to,back in self.fly:
                if t>=start:a.flight(p,key,to,(t-start)/1.25,back)
            if self.burst and t-self.burst<3.3:
                dt=t-self.burst
                for i in range(74):
                    x=(38+i*163)%a.W+15*sin(dt*3+i)
                    y=-36-(i%8)*35+dt*(235+i%5*26)
                    a.star(p,x,y,5+3*cos(t*6+i),a.PALETTE[ORDER[i%6]][2])
        finally:
            p.end()
            self.frametime=(time.monotonic()-begin)*1000


WATCH_STYLE="""
QFrame#watch{background:#13283d;border-radius:18px;}
QFrame#watch QPushButton{color:#d5eaf6;background:#233e56;border:1px solid #36546a;
    font-size:12px;min-height:19px;padding:5px 11px;border-radius:9px;}
QFrame#watch QPushButton:hover{background:#325971;color:#ffffff;}
QFrame#watch QPushButton:checked{background:#90efcf;color:#183545;border-color:#90efcf;}
QFrame#watch QComboBox{background:#233e56;color:#dceef6;font-size:12px;border:0;border-radius:7px;min-height:26px;}
QFrame#watch QComboBox QAbstractItemView{color:#183545;background:#fff;}
QFrame#watch QSlider::groove:horizontal {height:5px;background:#37536a;border-radius:2px;}
QFrame#watch QSlider::sub-page:horizontal {height:5px;background:#66d6b5;border-radius:2px;}
QFrame#watch QSlider::handle:horizontal {background:#f7e5ab;width:12px;margin:-4px 0;border-radius:6px;}
QLabel#watchTitle{color:#9bf6d7;font-size:14px;font-weight:700;}
QLabel#watchLine{color:#dceaf4;font-size:13px;}
QLabel#watchNote{color:#abc5d7;font-size:12px;}
QLabel#watchTime{color:#d2deec;font:14px "Consolas";font-weight:600;}
"""


class Chapters(QComboBox):
    dismissed=Signal()

    def hidePopup(self):
        super().hidePopup()
        self.dismissed.emit()


class Watch(QWidget):
    """A user-controlled visual playhead. Never pauses, changes or sends data to a job."""
    expand=Signal()
    updated=Signal()
    def __init__(self,*,large=False):
        super().__init__()
        self.large=large
        self.cap=800
        self.data={}
        self.last=None
        self.cursor=None
        self.playing=False
        self.inspecting=""
        self.current_role=""
        self.view_roles={}
        self.view_events=[]
        self.room=r=Observatory()
        self.room.inspect.connect(self.focus)
        host=QVBoxLayout(self);host.setContentsMargins(0,0,0,0)
        container,l=box("watch",10,6)
        container.setStyleSheet(WATCH_STYLE);host.addWidget(container)
        l.setContentsMargins(11,10,11,10)
        self.time_label=label("","watchTime")
        self.go=button("回看",self.replay)
        self.back=button("回到现在",self.live)
        self.speed=QComboBox()
        self.speed.addItems(["1 ×","4 ×","10 ×","25 ×"])
        self.speed.setCurrentIndex(2)
        self.speed.setAccessibleName("历史回看倍速")
        self.speed.setFixedWidth(69)
        self.slider=QSlider(Qt.Horizontal)
        self.slider.setMinimumWidth(85)
        self.slider.setAccessibleName("回看协作进度")
        self.slider.sliderMoved.connect(self.seek)
        self.slider.sliderPressed.connect(lambda:self.seek(self.slider.value()))
        self.slider.actionTriggered.connect(lambda *_:self.seek(self.slider.sliderPosition()))
        self.slider.setRange(0,0)
        self.sun=button("日景",self.toggle_day)
        self.sun.setToolTip("切换观察室的昼夜")
        self.rain=button("细雨",self.toggle_rain)
        self.rain.setCheckable(True)
        self.motion=button("静帧",self.toggle_motion)
        self.motion.setCheckable(True);self.motion.setToolTip("仅让画面静止，开发和计时照常")
        self.near=button("近看",r.toggle_zoom)
        self.near.setToolTip("双击工位近看，空格切换")
        r.zoomChanged.connect(lambda zoom:self.near.setText("全景" if zoom else "近看"))
        self.big=button("放大",self.expand.emit)
        self.big.setVisible(not large)
        self.go.setToolTip("回看实际工作记录，不会重复调用 Codex")
        self.panel=button("工位卡",None)
        self.panel.setCheckable(True);self.panel.setVisible(large)
        controls=row(self.go,self.time_label,self.slider,self.speed,self.back,self.sun,self.rain,
                     self.motion,self.near,self.big,self.panel,gap=6)
        controls.setStretch(2,1)
        l.addLayout(controls)
        l.addWidget(r,1)
        self.who=label("","watchTitle")
        self.what=label("","watchLine")
        self.what.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.what.setMinimumWidth(100)
        self.tip=label("点工位查看  ·  双击近看","watchNote")
        self.chapters=Chapters()
        self.chapters.setFixedWidth(122)
        self.chapters.setAccessibleName("跳到实际交接时刻")
        self.chapters.setToolTip("跳到开工、送审、退回或放行的那一刻。只改变回看位置。")
        self.chapters.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.chapters.view().setMinimumWidth(273)
        self.chapters.activated.connect(self.revisit)
        self.chapters.dismissed.connect(self.index_events,Qt.QueuedConnection)
        self.chapter_version=None
        detail=row(self.who,self.what,None,self.tip,self.chapters)
        detail.setStretch(1,1);detail.setStretch(2,0)
        l.addLayout(detail)
        self.timer=QTimer(self);self.timer.setInterval(80);self.timer.timeout.connect(self.tick)
        self.feed({})
        if not large:self.setFixedHeight(580)

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if not self.large:
            self.fit_height()
        self.tip.setVisible(self.width()>1020)
        self.rain.setVisible(self.width()>667)
        self.refresh_line()

    def fit_height(self):
        h=round(max(360,min(self.cap,(self.width()-22)*a.H/a.W+89)))
        if h!=self.height():self.setFixedHeight(h)

    def toggle_rain(self):
        self.room.rain=not self.room.rain
        self.room.update()
    def toggle_day(self):
        self.room.day=not self.room.day
        self.sun.setText("夜景" if self.room.day else "日景")
        self.room.update()
    def toggle_motion(self):
        self.room.animate(not self.motion.isChecked())
        self.motion.setText("动起来" if self.motion.isChecked() else "静帧")

    def showEvent(self,e):
        super().showEvent(e)
        self.last=time.monotonic()
        if self.playing:self.timer.start()
    def hideEvent(self,e):
        self.timer.stop()
        super().hideEvent(e)

    def replay(self):
        if self.playing:
            self.playing=False;self.timer.stop();self.draw()
            return
        if self.cursor is None or self.cursor>=self.end:
            self.cursor=0
            self.room.feed({},[],reset=True)
        self.playing=True
        self.last=time.monotonic()
        self.timer.start()
        self.draw()

    def seek(self,n):
        self.timer.stop();self.playing=False
        self.cursor=max(0,min(n,self.end))
        self.room.past=None;self.room.fly.clear();self.room.burst=None;self.room.flares.clear()
        self.draw()

    def tick(self):
        now=time.monotonic()
        delta=int((now-self.last)*1000*[1,4,10,25][self.speed.currentIndex()])
        self.last=now
        self.cursor=min(self.end,(self.cursor or 0)+delta)
        if self.cursor>=self.end:
            self.timer.stop()
            self.playing=False
        self.draw()

    @property
    def end(self):return self.data.get("elapsed",0)
    def live(self):
        self.timer.stop()
        self.playing=False;self.cursor=None
        self.room.past=None;self.room.fly.clear();self.room.burst=None;self.room.flares.clear()
        self.draw()

    def feed(self,data):
        if self.data.get("started")!=data.get("started"):
            self.room.past=None
            self.room.burst=None
            self.room.fly.clear();self.room.flares.clear()
            self.timer.stop()
            self.cursor=None
            self.playing=False
        self.data=data
        self.slider.setRange(0,self.end)
        self.index_events()
        self.draw()
    def index_events(self):
        events=self.data.get("events",[])
        version=(self.data.get("started"),len(events))
        if self.chapter_version==version or self.chapters.view().isVisible():return
        self.chapter_version=version
        self.chapters.clear()
        self.chapters.addItem("关键时刻")
        for ms,title,who in highlights(events):
            self.chapters.addItem(clock(ms)+"   "+title,(ms,who))
        self.chapters.setEnabled(self.chapters.count()>1)

    def revisit(self,index):
        value=self.chapters.itemData(index)
        self.chapters.setCurrentIndex(0)
        if value:
            when,who=value
            self.seek(when)
            if not who and self.room.zoom:self.room.toggle_zoom()
            self.room.choose(who)

    def draw(self):
        pos=self.cursor if self.cursor is not None else self.end
        self.view_roles,self.view_events=frame_at(self.data,pos)
        if not self.slider.isSliderDown():self.slider.setValue(pos)
        self.go.setText("暂停回看" if self.playing else "继续回看" if self.cursor is not None and pos<self.end else "回看")
        self.go.setEnabled(self.end>0)
        self.speed.setEnabled(self.end>0)
        self.back.setVisible(self.cursor is not None)
        self.time_label.setText(("回看  " if self.cursor is not None else "")+clock(pos))
        self.room.feed(self.view_roles,self.view_events)
        self.refresh_line()

    def focus(self,key):
        self.inspecting=key
        self.refresh_line()
    def refresh_line(self):
        if self.large:self.updated.emit()
        k=self.inspecting
        if k:
            info=self.view_roles.get(k,{})
            title=NAMES[k]+"   /   "+ROLES[k]
            text=info.get("note",DESCRIPTION[k])
        elif self.view_events:
            event=next((v for v in reversed(self.view_events) if v["kind"]!="turn"),self.view_events[0])
            title=clock(event["ms"])+"   "+NAMES[event["role"]]
            if event.get("to"):title+=" → "+NAMES[event["to"]]
            text=event["note"]
        else:
            title="自由观察"
            text="五位 Codex 搭档和一台自动测试仪。点选只改变观察视角。"
        self.who.setText(title)
        self.what.setToolTip(text)
        self.what.setText(self.what.fontMetrics().elidedText(text.replace("\n","  "),Qt.ElideRight,
                            max(100,self.width()-self.who.sizeHint().width()-(344 if self.width()>1020 else 194))))


class Cinema(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        from PySide6.QtWidgets import QLayout
        self.setWindowTitle("观察室  ·  只读  /  数字键 1–6 切换工位，空格近看")
        self.setWindowFlags(self.windowFlags()|Qt.WindowMaximizeButtonHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName("cinema")
        self.setStyleSheet("#cinema{background:#13283d;}")
        self.resize(1400,843)
        from .observer_panel import Roster
        layout=QHBoxLayout(self);layout.setContentsMargins(5,5,5,5);layout.setSpacing(7)
        # Let the sidebar disappear before its children impose the previous larger minimum.
        layout.setSizeConstraint(QLayout.SetNoConstraint)
        self.setMinimumSize(733,416)
        self.view=Watch(large=True)
        self.roster=Roster(self.view)
        self.view.panel.setChecked(True)
        self.view.panel.toggled.connect(self.fit_panel)
        layout.addWidget(self.view,1);layout.addWidget(self.roster)

    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.fit_panel()

    def fit_panel(self,*_):
        room=self.width()>=1100 and self.height()>=600
        self.view.panel.setVisible(room)
        self.roster.setVisible(room and self.view.panel.isChecked())
