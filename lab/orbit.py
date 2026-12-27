"""Two hardware variants, an exploded view and a spatial replay. All local."""
from __future__ import annotations
import time,math
import numpy as np
from PySide6.QtCore import Qt,QTimer,Signal,QPointF,QRectF,QSignalBlocker,QElapsedTimer
from PySide6.QtGui import QPainter,QImage,QPen,QColor,QFont,QPainterPath
from PySide6.QtWidgets import QWidget,QHBoxLayout,QVBoxLayout,QDialog,QCheckBox,QSlider,QStackedWidget,QPushButton,QSizePolicy
from .style import button,label,row,box,scroll,open_path
from .studio import options,combo,rule,VISUAL_STYLE,flexible
from .assembly import TYPES
from .scene import Scene,GROUPS,parent,STATION
from .replay import read_run
from .hardware import stamp

SPECIAL={
 'frame':('底盘与支撑','承托机构。驱动轮轴为零点，尾轮负责支撑。','242 × 100 mm · 轮距 122 mm'),
 'loom':('信号线与线束','外观只保留主要线束。引脚、过板方式和独立动力支路请逐线核对。','查看全车布线'),
 'obstacle':('仿真障碍物','模拟测距输出在车前出现 130 mm 目标，检查停车和净空恢复。','对应测距输入 PB8'),
 'road':('循迹与站码','黑线两侧的小标记区分站点。前方横标用于停车。','线宽 14 mm · 弯道 R265'),
 'base':('试验场地','白色平面用于区分黑色引导线，四周需要留缓冲空间。','约 1900 × 1100 mm')}
MODES=['assembly','warehouse','follow']

def slider(n,k=0):
    b=QSlider(Qt.Horizontal);b.setRange(0,n);b.setValue(k)
    b.setStyleSheet('QSlider::groove:horizontal{background:#d9e5e2;height:6px;border-radius:3px;}QSlider::sub-page:horizontal{background:#11936e;border-radius:3px;}QSlider::handle:horizontal{background:white;border:2px solid #06785e;width:13px;margin:-5px;border-radius:8px;}')
    return b
def tag(p,x,y,s,accent=False):
    fm=p.fontMetrics()
    w=fm.horizontalAdvance(s)+23
    r=QRectF(x-w/2,y-14,w,28)
    p.setPen(Qt.NoPen);p.setBrush(QColor('#0a715e' if accent else '#143e3f'));p.drawRoundedRect(r,7,7)
    p.setPen(QColor('#fbffff'));p.drawText(r,Qt.AlignCenter,s)
    return r

class Orbit(QWidget):
    picked=Signal(str)
    def __init__(self,owner):
        super().__init__()
        self.ui=owner;self.s=owner.s;self.r=owner.r
        self.p0=None;self.drag=False;self.fast=False;self.bad=''
        self.setMinimumSize(310,218);self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True);self.setCursor(Qt.OpenHandCursor)
        self.setAccessibleName('可旋转三维装配图')
        self.home()
    def home(self,mode=0):
        self.yaw,self.tilt=[(-54,27),(-90,89.95),(-90,6),(-48,-58)][mode]
        if self.s.mode=='warehouse' and mode==0:self.yaw,self.tilt=-90,57
        self.reset_scale()
    def reset_scale(self):
        self.zoom=1.;self.pan=[0.,0.];self.update()
    def wheelEvent(self,e):
        z=self.zoom
        self.set_zoom(1.16**(e.angleDelta().y()/120))
        u,v=(e.position().x()-self.width()*.5)/self.height(),e.position().y()/self.height()-.5
        self.pan=[(a-b)*self.zoom/z+b for a,b in zip(self.pan,[u,v])]
        e.accept()
    def set_zoom(self,factor):
        self.zoom=max(.46,min(self.zoom*factor,14));self.update()
    def mousePressEvent(self,e):
        self.p0=self.last=e.position();self.drag=False
        self.setCursor(Qt.ClosedHandCursor)
    def mouseMoveEvent(self,e):
        if self.p0 is None:return
        d=e.position()-self.last
        if not self.drag and (e.position()-self.p0).manhattanLength()<4:return
        self.drag=True;self.last=e.position()
        if e.buttons()&Qt.LeftButton and not e.modifiers()&Qt.ShiftModifier:
            self.yaw=(self.yaw-.4*d.x())%360
            self.tilt=min(89.95,max(-89.95,self.tilt+.4*d.y()))
        else:
            self.pan[0]+=d.x()/self.height();self.pan[1]+=d.y()/self.height()
        self.update()
    def mouseReleaseEvent(self,e):
        if not self.drag and e.button()==Qt.LeftButton and self.p0 is not None:
            key=self.r.pick(e.position().x()/self.width(),e.position().y()/self.height())
            if key:self.picked.emit(parent(key))
            elif not self.s.only:self.picked.emit('')
        self.p0=None;self.drag=False
        self.setCursor(Qt.OpenHandCursor);self.update()
    def mouseDoubleClickEvent(self,e):
        self.home();self.p0=None;self.drag=False
    def paintEvent(self,e):
        p=QPainter(self)
        try:
            if not self.bad:
                try:self.draw(p,self.width(),self.height(),1.06 if self.fast or self.drag else 1.88)
                except Exception as exc:self.bad=str(exc);self.ui.pause()
            if self.bad:
                p.fillRect(self.rect(),QColor('#edf4f2'));p.setPen(QColor('#233b41'))
                p.drawText(self.rect().adjusted(20,20,-20,-20),Qt.AlignCenter|Qt.TextWordWrap,'图形设备暂不可用，请返回整机外观。\n'+self.bad)
        finally:p.end()
    def into_image(self):
        im=QImage(self.size()*2,QImage.Format_RGB32)
        p=QPainter(im)
        try:
            p.scale(2,2);self.draw(p,self.width(),self.height(),2.65)
        finally:p.end()
        self.update();return im
    def draw(self,p,w,h,ss):
        p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
        r=self.r;s=self.s
        img=r.paint(s,w,h,self.yaw,self.tilt,self.zoom,self.pan,ss)
        area=QPainterPath();area.addRoundedRect(QRectF(0,0,w,h),11,11)
        p.setClipPath(area);p.drawImage(QRectF(0,0,w,h),img)
        f=QFont('Microsoft YaHei UI');f.setPixelSize(13);f.setBold(True);p.setFont(f)
        if s.mode=='warehouse' and self.tilt>=0:
            for k,m in STATION.items():
                pos=m@np.array([0,198,0,1])
                x,y=r.project(*pos[:3],w,h)
                if 53<x<w-53 and 25<y<h-24:tag(p,x,y,{'H':'H   起点','A':'A   取货','B':'B   卸货'}[k],True)
        if s.select and not s.only:
            ids=[i+1 for i,k in enumerate(GROUPS) if parent(k)==s.select]
            ys,xs=np.nonzero(np.isin(r.ids[::3,::3],ids))
            if len(xs):
                k=int(np.argmin((xs-np.median(xs))**2+(ys-np.median(ys))**2))
                x,y=3*xs[k]*w/r.ids.shape[1],3*ys[k]*h/r.ids.shape[0]
                title=self.ui.get_name(s.select)
                limit=p.fontMetrics().horizontalAdvance(title)*.5+23
                tx=limit if x<w/2 else w-limit
                ty=max(63,min(h-62,y-74 if y>h*.42 else y+74))
                a,b=QPointF(x,y),QPointF(tx,ty)
                for c,t in [('#ffffff',4),('#04765c',1.8)]:
                    p.setPen(QPen(QColor(c),t));p.drawLine(a,b)
                p.setBrush(QColor('#27bf86'));p.setPen(QPen(QColor('#ffffff'),2));p.drawEllipse(a,5,5)
                tag(p,tx,ty,title,True)
        # True orthographic scale at all zoom levels.
        size=r.scale*min(112,w*.21)/h
        length=max(i*10.**j for j in range(-4,6) for i in (1,2,5) if i*10.**j<=size)
        span=h*length/r.scale
        p.setPen(QPen(QColor('#143e3f'),2))
        p.drawLine(QPointF(20,h-21),QPointF(20+span,h-21))
        for x in [20,20+span]:p.drawLine(QPointF(x,h-25),QPointF(x,h-17))
        p.drawText(QPointF(span+29,h-16),f'{length:g} mm')
        if s.mode!='assembly':
            d,name=s.info()
            tag(p,114,27,f"{s.frame*.2+.2:05.2f} s    /    {name}")
        p.setPen(QColor('#456660'))
        p.drawText(QRectF(w-220,h-37,202,30),Qt.AlignVCenter|Qt.AlignRight,TYPES[self.ui.v]+'版   ·   '+('结构示意' if s.mode=='assembly' else '仿真回放'))
class ThreeD(QDialog):
    def __init__(self,win,mode=0,start=0):
        super().__init__(win)
        self.win=win;self.st=win.studio;self.m=self.st.m;self.v=self.st.v
        self.setWindowTitle('仓储搬运机器人  ·  三维装配与试车')
        self.resize(min(1320,win.width()-26),min(806,win.height()-34));self.setStyleSheet(VISUAL_STYLE)
        self.notice=''
        try:data=read_run(self.m.path)
        except (ValueError,KeyError,OSError,TypeError):
            data=None;self.notice='先编译并自检即可启用三维试车。'
        self.s=Scene(data);self.r=None
        self.timer=QTimer(self);self.timer.setTimerType(Qt.PreciseTimer);self.timer.setInterval(32)
        self.clock=QElapsedTimer()
        self.timer.timeout.connect(self.advance)
        from .render3d import Renderer
        self.r=Renderer(self.m.path/'views'/(self.v+'-mesh.npz'))
        try:self.setup_view(mode,start)
        except Exception:self.dispose();raise
    def setup_view(self,mode,start):
        w=QVBoxLayout(self);w.setContentsMargins(15,14,15,13);w.setSpacing(10)
        self.modes=options(['装配拆解','全场试车','跟随小车'],self.change,'option')
        self.modes.opts[1].setEnabled(bool(self.s.data));self.modes.opts[2].setEnabled(bool(self.s.data))
        fit=button('尺寸试算',self.fit_dialog,'smallBtn');fit.setEnabled(bool(self.s.data))
        w.addLayout(row(label('三维视图','title'),label(TYPES[self.v]+'版','badge'),12,self.modes,None,
                 fit,button('保存视图',self.save,'smallBtn','folder'),button('关闭',self.reject,'smallBtn')))
        b=QHBoxLayout();w.addLayout(b,1);b.setSpacing(12)
        self.view=Orbit(self);self.view.picked.connect(self.pick)
        b.addWidget(self.view,1)
        self.sidebar,side=box('card',14,10);self.sidebar.setFixedWidth(261)
        b.addWidget(self.sidebar)
        side.addWidget(label('观察角度','h3'))
        side.addLayout(row(*(button(v,lambda i=i:self.view.home(i),'smallBtn') for i,v in enumerate(['立体','俯视','侧面','车底'])),gap=4))
        side.addLayout(row(button('−',lambda:self.view.set_zoom(.8),'mini'),button('复位视图',self.view.home,'smallBtn'),
                           button('＋',lambda:self.view.set_zoom(1.25),'mini'),None,label('拖动旋转','small')))
        side.addWidget(rule())
        self.parts=combo();self.parts.addItem('点模型查看部件','')
        keys=[k for k in self.m.modules if k in GROUPS]+['frame','loom','road','base','obstacle']
        for k in keys:self.parts.addItem(self.get_name(k),k)
        self.parts.currentIndexChanged.connect(lambda _:self.pick(self.parts.currentData()))
        side.addWidget(self.parts)
        self.note=label('','muted',True);self.note.setAlignment(Qt.AlignTop|Qt.AlignLeft)
        info,area=box('',0,8)
        area.addWidget(self.note);area.addStretch()
        side.addWidget(scroll(info),1)
        self.only=QCheckBox('仅看所选部件');self.only.toggled.connect(self.isolate)
        side.addWidget(self.only)
        self.follow=button('查看接线',self.goto,'primary','box')
        self.ask=button('问 Codex',self.question,'smallBtn')
        side.addLayout(row(self.follow,self.ask,gap=5))
        self.switch=QStackedWidget();self.switch.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.switch.setFixedHeight(91);w.addWidget(self.switch)
        panel,l=box('card',10,7);self.switch.addWidget(panel)
        self.spread=slider(100);self.lift=slider(120,120)
        self.percent=label('0 %','h3');self.mm=label('12 mm','h3')
        self.percent.setFixedWidth(58);self.mm.setFixedWidth(73)
        self.spread.valueChanged.connect(self.adjust);self.lift.valueChanged.connect(self.adjust)
        l.addLayout(row(label('拉开部件','muted'),self.spread,self.percent,14,label('升降行程','muted'),self.lift,self.mm))
        self.hide={}
        for name,key in [('货盘和纸箱','pallet'),('托板','platform'),('线束','loom')]:
            cb=self.hide[key]=QCheckBox(name);cb.setChecked(True);cb.toggled.connect(self.adjust)
        l.addLayout(row(*self.hide.values(),None,
            button('整车',lambda:self.preset(0),'smallBtn'),button('拆盖看内部',lambda:self.preset(1),'smallBtn'),
            button('分层拆解',lambda:self.preset(2),'smallBtn')))
        if self.s.data:
            panel,l=box('card',10,7);self.switch.addWidget(panel)
            self.play=button('播放',self.toggle,'primary','play')
            self.speed=combo(['0.5×','1×','2×','4×'],78);self.speed.setCurrentIndex(2)
            self.timeline=slider(self.s.max_frame*10,min(self.s.max_frame,start)*10)
            self.timeline.sliderPressed.connect(self.pause);self.timeline.valueChanged.connect(self.seek)
            self.timeline.setSingleStep(10)
            self.time=label('','muted');self.time.setMinimumWidth(124)
            l.addLayout(row(self.play,self.timeline,self.time,self.speed))
            self.stats=label('','muted')
            self.events=combo(minw=164);self.events.setMaximumWidth(212)
            for name,i in self.s.events.items():self.events.addItem(f'{(i+1)*.2:05.2f} s     {name}',i)
            self.events.activated.connect(lambda j:self.jump(self.events.itemData(j)))
            l.addLayout(row(self.stats,None,label('跳到','small'),self.events,
                 button('A 取货',lambda:self.jump(self.s.pick),'smallBtn'),
                 button('B 卸货',lambda:self.jump(self.s.drop),'smallBtn')))
        self.foot=label('','small',True);w.addWidget(self.foot)
        for b in self.findChildren(QPushButton):b.setAutoDefault(False)
        self.change(mode if self.s.data else 0)
    def get_name(self,k):
        if k in SPECIAL:return SPECIAL[k][0]
        return self.m.title(k,self.v)
    def pick(self,key):
        key=key or ''
        if self.only.isChecked() and not key:self.only.setChecked(False)
        self.s.select=key
        with QSignalBlocker(self.parts):self.parts.setCurrentIndex(self.parts.findData(key))
        if key in SPECIAL:
            title,about,params=SPECIAL[key];text=f'{title}\n\n{about}\n\n{params}'
        elif key:
            a=self.m.modules[key];text=a['title']+'\n\n'+a['role']+'\n\n'+a['pins']+'\n\n'+a['check']
        else:
            text=('左键拖动旋转，滚轮缩放。右键拖动平移，双击复位。\n\n点选部件可查用途和接线。滑动下方的拆解条，将各层拉开后选取被挡住的器件。'
                  if self.s.mode=='assembly' else '模型按仿真读回位置运动。可在下方选择事件，拖动时间轴查看取放货盘的过程。\n\n点选部件可回到接线图。')
        self.note.setText(text)
        self.only.setEnabled(bool(key))
        if self.s.mode=='assembly' and key in self.hide and not self.hide[key].isChecked():self.hide[key].setChecked(True)
        if key=='loom' and self.s.mode=='assembly':self.spread.setValue(0)
        self.follow.setText('装配指南' if key in ('frame','pallet','base') else '查看接线' if key else '全车布线')
        if self.s.only:self.view.reset_scale()
        self.view.update()
    def isolate(self,on):
        self.s.only=on
        if on and self.s.select=='loom':self.spread.setValue(0)
        self.spread.setEnabled(not on)
        for c in self.hide.values():c.setEnabled(not on)
        self.hide['loom'].setEnabled(not on and not self.spread.value())
        self.view.reset_scale()
    def preset(self,i):
        self.only.setChecked(False)
        self.pick('')
        self.spread.setValue(82 if i==2 else 0)
        self.lift.setValue(120)
        for key,cb in self.hide.items():cb.setChecked(i!=1)
        self.view.home()
        if i==1:self.view.tilt=52
    def change(self,i):
        self.pause()
        self.modes.opts[i].setChecked(True);self.s.mode=MODES[i]
        self.switch.setCurrentIndex(int(i>0));self.only.setChecked(False);self.only.setVisible(not i)
        with QSignalBlocker(self.parts):
            for j in range(1,self.parts.count()):
                key=self.parts.itemData(j)
                self.parts.model().item(j).setEnabled(bool(i) or key not in ('base','obstacle','road'))
        self.pick('');self.view.home()
        if i==0:self.adjust()
        else:
            self.s.hidden.clear();self.seek(self.timeline.value())
            self.foot.setText('软件试车 · 每 200 ms 一次采样，帧间插值。车轮转角按无滑移估算，货物按托板接触关系示意。')
    def adjust(self):
        k=self.spread.value()
        self.s.explosion=k/100.;self.s.lift=self.lift.value()/120.
        self.percent.setText(str(k)+' %');self.mm.setText(f'{12*self.s.lift:.1f} mm')
        self.s.hidden={key for key,cb in self.hide.items() if not cb.isChecked()}
        self.hide['loom'].setEnabled(not k and not self.s.only)
        if k and self.s.select=='loom':self.pick('')
        hint='拆解时线束自动隐藏，层间距离仅用于区分部件。' if k else '线束与安装位置简化。尺寸按实物核对，连接以逐线图为准。'
        self.foot.setText(self.notice+hint+'  右键拖动平移，双击复位。')
        self.view.update()
    def seek(self,t):
        self.s.frame=t/10.
        d,state=self.s.info()
        self.time.setText(f'{self.s.frame*.2+.2:05.2f} / {(self.s.max_frame+1)*.2:.1f} s')
        z=float(np.interp(self.s.frame,np.arange(len(self.s.samples)),self.s.samples[:,3])*12)
        self.stats.setText(f"{state}    ·    托板 {94+z:.1f} mm    /    托轨 100 mm    ·    {'有货' if d['flags']&8 else '空车'}")
        with QSignalBlocker(self.events):
            self.events.setCurrentIndex(max(i for i in range(self.events.count()) if self.events.itemData(i)<=self.s.frame))
        self.view.update()
    def jump(self,i):
        self.pause();self.timeline.setValue(i*10)
    def toggle(self):
        if self.timer.isActive():return self.pause()
        if self.timeline.value()==self.timeline.maximum():self.timeline.setValue(0)
        self.view.fast=True;self.play.setText('暂停')
        self.carry=0.
        self.clock.start();self.timer.start()
    def pause(self):
        if self.timer.isActive():
            self.timer.stop();self.view.fast=False
            self.play.setText('播放');self.view.update()
    def advance(self):
        # Integrate on elapsed time; a slow GPU need not step every intermediate frame.
        amount=self.carry+min(self.clock.restart(),180)*(.5,1,2,4)[self.speed.currentIndex()]/20
        self.carry=amount-int(amount)
        if amount>=1:
            self.timeline.setValue(self.timeline.value()+int(amount))
        if self.timeline.value()>=self.timeline.maximum():self.pause()
    def save(self):
        self.pause()
        folder=self.m.path/'exports'
        try:
            folder.mkdir(exist_ok=True);dest=folder/(TYPES[self.v]+'三维示意-'+stamp()+'.png')
            if not self.view.into_image().save(str(dest)):raise OSError('无法写入视图')
            open_path(folder)
        except Exception as e:self.win.error(str(e))
    def fit_dialog(self):
        from .clearance import Fit
        self.pause()
        dialog=Fit(self)
        dialog.exec();dialog.deleteLater()
    def question(self):
        self.pause()
        part=self.get_name(self.s.select) if self.s.select else '整车'
        note='' if self.s.mode=='assembly' else f' 仿真时间 {self.s.frame*.2+.2:.2f} 秒，阶段为{self.s.info()[1]}。'
        self.accept()
        self.win.ask('我在查看'+TYPES[self.v]+'版的三维图，选中'+part+'。'+note+'请结合接线表和装配手册，解释这个部分怎样安装、起什么作用，给出断电检查方法。')
    def goto(self):
        self.pause();key=self.s.select
        self.accept();self.win.tab(0)
        if key in ('pallet','frame','base'):
            from .guide import Guide
            dialog=Guide(self.win,1 if key=='base' else 3);dialog.exec();dialog.deleteLater()
        elif not key or key=='loom':
            self.st.set_map(3);self.st.page(1)
        else:
            self.st.set_map(0);self.st.focus_path('mod',{'road':'line','obstacle':'range'}.get(key,key))
    def dispose(self):
        self.timer.stop()
        if self.r:self.r.close();self.r=None
