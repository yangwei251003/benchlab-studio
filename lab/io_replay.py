"""Read-only, evidence-bound timeline. No simulated turn is treated as a device sample."""
from __future__ import annotations
from bisect import bisect_right
from PySide6.QtCore import Qt,QTimer,QSignalBlocker,Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QComboBox,QWidget,QSlider,QVBoxLayout,QSizePolicy

from .canvas import rect,disc,line,text,init_painter,INK,TEAL,MUTE,WHITE,LEFT,RIGHT,BLUE,AMBER
from .evidence import check
from .io_fixture import labels
from .io_plan import lamp_color
from .style import label,button,row
from .workspace import read_json


class PixelHistory:
    """Forward play applies changes once. Seeking back reconstructs the panel from its first refresh."""
    def __init__(self,changes):
        self.changes=changes
        self.pos=0
        self.buffer=None

    def at(self,index):
        if self.pos and self.changes[self.pos-1][0]>index:
            self.pos=0
            self.buffer=None
        while self.pos<len(self.changes):
            frame,start,hex_data=self.changes[self.pos]
            if frame>index:break
            self.pos+=1
            if start<0:
                self.buffer=None
                continue
            if self.buffer is None:self.buffer=bytearray(1024)
            block=bytes.fromhex(hex_data)
            self.buffer[start:start+len(block)]=block
        return self.buffer


class Trace(QWidget):
    seek=Signal(int)
    def __init__(self,d):
        super().__init__()
        self.d=d;self.r=None;self.index=0
        self.setMinimumHeight(215)
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("时间轴。拖动游标选择采样时刻，也可用下方滑块或方向键。")
        self.setToolTip("上方浅色是原始输入，下方深色是通过滤波的有效输入。点击或拖动可查看当拍输出。")

    def load(self,r):
        self.r=r;self.index=0;self.series=[]
        self.pixels=PixelHistory(r["display"].get("changes",[]) if r else [])
        if r:
            values=r["frames"]
            for i,a in enumerate(self.d["inputs"]):
                tracks=[]
                for field in (1,2):
                    edges=[]
                    on=None
                    for j,b in enumerate(values):
                        if b[field]&(1<<i):
                            if on is None:on=j
                        elif on is not None:
                            edges.append((on,j));on=None
                    if on is not None:edges.append((on,len(values)))
                    tracks.append(edges)
                self.series.append((a,tracks))
        self.update()

    def move(self,event):
        if not self.r or self.width()<5:return
        x=event.position().x()*1120/self.width()
        limit=len(self.r["frames"])
        if x<=813:self.seek.emit(min(limit-1,max(0,int((x-158)/636*limit))))

    def mousePressEvent(self,event):self.move(event)
    def mouseMoveEvent(self,event):
        if event.buttons()&Qt.LeftButton:self.move(event)

    def paintEvent(self,event):
        if not self.r:return
        p=QPainter(self)
        try:
            init_painter(p)
            h=min(755,max(400,self.height()*1120/self.width()))
            p.scale(self.width()/1120,self.height()/h)
            self.draw(p,h)
        finally:p.end()

    def draw(self,p,h):
        rect(p,0,0,1120,h,"#f5f9f8",12)
        frames=self.r["frames"]
        ms,raw,effective,state,value,pulse,leds,online,display=frames[self.index]
        count=len(frames);dx=636/count
        text(p,"输入  /  滤波",15,10,143,36,18,INK,True,LEFT)
        for i in range(6):
            x=158+636*i/5
            text(p,f"{count*i/500:g}s",x-36,10,72,34,15,MUTE,True,mono=True)
            line(p,[(x,44),(x,h-15)],"#d3e2df",1.1,True)
        for start,*_ in self.r["steps"]:
            x=158+dx*start/10
            line(p,[(x,45),(x,h-15)],"#d9dfdc",.8)
        adc="samples" in self.r
        rh=(h-64)/(len(self.series)+1+adc)
        for i,(a,tracks) in enumerate(self.series):
            y=47+i*rh
            active=effective&(1<<i)
            disc(p,21,y+rh/2,5,TEAL if active else AMBER if raw&(1<<i) else "#c8d9d6")
            text(p,a["label"],34,y,118,rh,min(19,rh*.69),TEAL if active else INK,True,LEFT)
            rect(p,158,y+2,636,rh-4,"#e8efed",2)
            for k,edges in enumerate(tracks):
                for start,end in edges:
                    rect(p,158+dx*start,y+rh*(.12 if k==0 else .45),max(1,dx*(end-start)),
                         rh*(.22 if not k else .43),"#92c3d6" if k==0 else TEAL,1)
        if adc:
            y=h-17-2*rh
            pot=self.d.get("pot")
            text(p,(pot["pin"]+"  旋钮" if pot else "HX711  原码"),15,y,133,rh,16,TEAL,True,LEFT)
            rect(p,158,y+2,636,rh-4,"#e4f1eb",3)
            samples=self.r["samples"]
            from .targets import profile
            maximum=profile(self.d).adc_max if pot else max([abs(s[1]) for s in samples]+[1])
            line(p,[(158,y+rh/2),(794,y+rh/2)],"#b3cac2",1)
            last=None
            if pot:
                # Constant value over a stimulus, at most 400 transitions.
                for start,ms,_,_,s in self.r["steps"]:
                    x=158+dx*start/10
                    end=x+dx*ms/10
                    level=y+rh*(.88-.76*s/maximum)
                    line(p,[(x,last if last is not None else level),(x,level),(end,level)],TEAL,2.2)
                    last=level
            else:
                for t,s in samples:
                    point=(158+dx*(t/10+.5),y+rh*(.5-.4*s/maximum))
                    if last and t-last[0]==100:line(p,[last[1],point],TEAL,2.2)
                    disc(p,*point,min(2.6,2+dx),TEAL)
                    last=(t,point)
        y=h-17-rh
        servo=self.d["servo"]
        text(p,"PWM  µs" if servo else "应用状态",15,y,133,rh,16,BLUE,True,LEFT)
        maximum=2000 if servo else max(1,max(r[3] for r in frames))
        prev=None
        for j,r in enumerate(frames):
            value_now=r[5 if servo else 3]
            if value_now!=prev:
                if prev is not None:
                    level=y+rh*(.87-.72*prev/maximum)
                    line(p,[(158+dx*a0,level),(158+dx*j,level),
                            (158+dx*j,y+rh*(.87-.72*value_now/maximum))],BLUE,2.8)
                a0=j;prev=value_now
        level=y+rh*(.87-.72*prev/maximum)
        line(p,[(158+dx*a0,level),(794,level)],BLUE,2.8)
        x=158+(self.index+.5)*dx
        line(p,[(x,43),(x,h-12)],"#e38c34",2.6)
        disc(p,x,44,5,"#e38c34")
        rect(p,817,12,292,h-24,WHITE,11,"#d7e4df")
        text(p,f"{ms/1000:.2f}  s",837,19,157,50,29,INK,True,LEFT,mono=True)
        text(p,f"{self.index+1} / {count}",991,20,104,49,16,MUTE,True,RIGHT)
        for i,led in enumerate(self.d["leds"]):
            disc(p,1084-i*17,85,6,lamp_color(led) if leds&(1<<i) else "#d8e2e2")
        label0=self.d.get("states",{}).get(str(state),str(state))
        text(p,"状态  "+label0,837,67,251-17*len(self.d["leds"]),36,21,TEAL,True,LEFT)
        text(p,f"值 {value}    "+(f"PWM {pulse} µs" if servo else "LED "+(labels(self.d["leds"],leds) or "—")),
             837,103,247,34,18,INK,True,LEFT)
        if self.d["oled"]:
            rect(p,836,148,254,132,"#102e38",9)
            for i,s in enumerate(display):
                text(p,s,849,154+i*30,230,30,21,"#9bfbf7",True,LEFT,mono=True)
            text(p,"显示缓冲    /    "+("已应答" if online else "尚无应答"),836,282,254,32,16,TEAL if online else AMBER,True,LEFT)
            disp=self.r["display"]
            text(p,f"全程 I²C  {disp['payload']} B  ·  NACK {disp['nacks']}",836,315,254,30,15,MUTE,False,LEFT)
            if h>=524:
                buf=self.pixels.at(self.index)
                text(p,"当帧 I²C 像素  ·  分块刷新",836,353,253,31,15,MUTE,True,LEFT)
                rect(p,839,388,248,124,"#122c34",6)
                if buf is None:
                    text(p,"未点亮" if disp["nacks"] else "等待点亮指令",842,391,242,117,17,"#a8c7cb")
                for k,b in enumerate(buf or ()):
                    if not b:continue
                    for j in range(8):
                        if b>>j&1:rect(p,845+1.8*(k%128),392+1.8*((k//128)*8+j),1.9,1.9,"#87eff1")
        else:
            text(p,"LED 指令",837,160,247,30,18,MUTE,True,LEFT)
            for i,led in enumerate(self.d["leds"]):
                disc(p,853,219+37*i,10,lamp_color(led) if leds&(1<<i) else "#ced8da")
                text(p,led["label"],883,199+37*i,205,40,18,INK,True,LEFT)
        if h>=573 or h<524:
            text(p,"临时输入  ·  未作验收" if self.r.get("trial") else f"本场景  {self.r['checks']}  项断言",836,h-53,253,34,16,MUTE,True,LEFT)


class Replay(QWidget):
    def __init__(self,folder,worker=None):
        super().__init__()
        self.worker=worker
        self.folder=folder
        self.d=read_json(folder/"io.json")
        self.runs=[];self.steps=[];self.run=None
        self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.setInterval(30)
        l=QVBoxLayout(self)
        l.setContentsMargins(0,1,0,1);l.setSpacing(6)
        self.cases=QComboBox();self.cases.setAccessibleName("选择软件场景")
        self.cases.setMinimumWidth(110);self.cases.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.cases.currentIndexChanged.connect(self.choose)
        self.state=label("","badge")
        self.try_btn=button("改输入试跑",self.edit,"plain","wave")
        from .targets import profile
        title=label(profile(self.d).short+" 回放","h3")
        title.setToolTip(profile(self.d).boundary)
        top=row(title,self.cases,self.state,self.try_btn,gap=9);top.setStretch(1,1);l.addLayout(top)
        self.chart=Trace(self.d);l.addWidget(self.chart,1)
        self.caption=label("","muted",True);l.addWidget(self.caption)
        self.slider=QSlider(Qt.Horizontal);self.slider.setAccessibleName("采样时刻");self.slider.valueChanged.connect(self.update_frame)
        self.chart.seek.connect(self.slider.setValue)
        self.play=button("播放",self.toggle,"primary")
        self.prev=button("上一步",lambda:self.jump(-1),"plain")
        self.next=button("下一步",lambda:self.jump(1),"plain")
        self.speed=QComboBox();self.speed.addItems(["0.33×","1×","3×","10×"]);self.speed.setCurrentIndex(1)
        self.speed.setAccessibleName("回放速度")
        l.addLayout(row(self.play,self.prev,self.slider,self.next,self.speed,gap=6))
        self.notify=label("","small",True);l.addWidget(self.notify)

    def refresh(self):
        self.stop()
        valid,why=check(self.folder)
        data=read_json(self.folder/"build/simulation.json",{}) if valid else {}
        self.runs=data.get("runs",[])
        self.official=len(self.runs)
        self.try_btn.setVisible(bool(self.worker and self.runs))
        with QSignalBlocker(self.cases):
            self.cases.clear()
            for i,r in enumerate(self.runs):
                prefix=f"{i+1:02}"
                self.cases.addItem(r["name"] if r["name"].startswith(prefix+" ") else prefix+"    "+r["name"])
        ok=bool(self.runs)
        for w in (self.cases,self.slider,self.prev,self.next,self.play,self.speed,self.chart):w.setVisible(ok)
        self.state.setText(f"{len(self.runs)} 组  ·  {data.get('ticks',0)} 帧" if ok else "待验证")
        self.caption.setText("" if ok else why+"。先在此页运行软件验证。")
        self.hint="浅蓝为注入，深绿为滤波后有效，橙线为当前帧。10 ms 逻辑步长，未模拟机械行程、真实时钟和电流。"
        self.notify.setText(self.hint)
        self.choose(0 if ok else -1)

    def edit(self):
        if not self.run or not self.worker:return
        from .io_trial_ui import Inputs
        self.stop()
        editor=Inputs(self,self.d,self.run)
        if editor.exec():self.try_case(editor.rows,editor.offline.isChecked(),editor.events)
        editor.deleteLater()

    def try_case(self,rows,offline=False,events=None):
        from .io_trial import run_trial
        folder=self.folder
        def done(result):
            if not check(folder)[0]:self.refresh();return
            if len(self.runs)>self.official:
                self.runs.pop()
                with QSignalBlocker(self.cases):self.cases.removeItem(self.official)
            self.runs.append(result)
            self.cases.addItem("临时试验 · 未作验收")
            self.cases.setCurrentIndex(self.official)
            self.slider.setValue(self.slider.maximum())
        self.worker(lambda:run_trial(folder,rows,offline,events),done,"正在回放临时输入，不改动正式工程…")

    def choose(self,i):
        self.stop()
        self.run=self.runs[i] if 0<=i<len(self.runs) else None
        self.chart.load(self.run)
        if self.run:
            self.notify.setText("临时输入，不计入验收。选择其他场景可对照原结果，离开此页将清除临时结果。" if self.run.get("trial") else self.hint)
            self.sample_ms=[a for a,b in self.run.get("samples",[])]
            self.steps=[s[0]//10 for s in self.run["steps"]]
            self.slider.setRange(0,len(self.run["frames"])-1)
            self.slider.setValue(0);self.update_frame(0)
    def jump(self,direction):
        if not self.run:return
        k=self.slider.value()
        idx=bisect_right(self.steps,k)-1
        if direction<0 and self.steps[idx]<k:idx+=1
        idx=max(0,idx+direction)
        self.slider.setValue(self.steps[idx] if idx<len(self.steps) else self.slider.maximum())
    def update_frame(self,k):
        if not self.run:return
        self.chart.index=k;self.chart.update()
        i=bisect_right(self.steps,k)-1
        start,ms,names,want,*extra=self.run["steps"][i]
        adc=""
        if extra:
            at=bisect_right(self.sample_ms,k*10)-1
            adc="  ·  采集未就绪"
            if at>=0:
                t,code=self.run["samples"][at]
                adc=f"  ·  原码 {code}  "+("新样本" if t==k*10 else f"已过 {k*10-t} ms")
        if "clock_ms" in self.run:adc+=f"  ·  固件时钟 {self.run['clock_ms'][k]} ms"
        self.caption.setText(f"步骤 {i+1} / {len(self.steps)}     {start}–{start+ms} ms     激活  {names or '无'}     ·     "+
                             ("仅观察" if self.run.get("trial") else "核对  "+" / ".join(k for k in want) if want else "过渡段")+adc)
        self.prev.setEnabled(k>0);self.next.setEnabled(k<self.slider.maximum())
    def toggle(self):
        if self.timer.isActive():self.stop()
        elif self.run:
            if self.slider.value()==self.slider.maximum():self.slider.setValue(0)
            self.timer.start();self.play.setText("暂停")
    def tick(self):
        self.slider.setValue(self.slider.value()+[1,3,9,30][self.speed.currentIndex()])
        if self.slider.value()>=self.slider.maximum():self.stop()
    def stop(self):
        self.timer.stop();self.play.setText("播放")
    def hideEvent(self,event):
        self.stop()
        super().hideEvent(event)
