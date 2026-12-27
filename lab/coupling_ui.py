"""Read back the ideal signal chain with a shared voltage scale and cursor."""
import bisect
from PySide6.QtCore import Qt,Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QDialog,QVBoxLayout,QWidget,QSlider,QComboBox
from . import coupling
from .canvas import init_painter,rect,line,disc,text,LEFT,RIGHT
from .style import label,button,row


class Trace(QWidget):
    position=Signal(int)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumHeight(194)
        self.rows=[]
        self.index=0
        self.setAccessibleName("联动仿真输入与输出")

    def set_rows(self,rows):
        self.rows=rows
        self.times=[r[0] for r in rows]
        self.index=0
        self.update()

    def scrub(self,e):
        if not self.rows:return
        first,last=self.times[0],self.times[-1]
        t=first+(last-first)*max(0,min(1,(e.position().x()-58)/max(1,self.width()-94)))
        index=bisect.bisect_left(self.times,t)
        if index>=len(self.times) or index and self.times[index]-t>t-self.times[index-1]:index-=1
        self.position.emit(index)

    def mousePressEvent(self,e):self.scrub(e)
    def mouseMoveEvent(self,e):self.scrub(e)

    def paintEvent(self,e):
        p=QPainter(self)
        try:
            init_painter(p)
            w,h=self.width(),self.height()
            rect(p,0,0,w,h,"#113938",14)
            if len(self.rows)<2:return
            start,end=self.times[0],self.times[-1]
            high=max(max(u,v) for t,u,v in self.rows) or 3.3
            x=lambda t:58+(t-start)*(w-94)/max(1e-15,end-start)
            y=lambda u:h-32-u/high*(h-90)
            orange="#ffbe77";mint="#50e2bd";white="#e2fffb";quiet="#aacac6"
            for i in range(6):
                t=start+(end-start)*i/5
                line(p,[(x(t),46),(x(t),h-29)],"#295352",1)
                text(p,f"{t:.4g}",x(t)-34,h-28,68,24,12,quiet,mono=True)
            for i in range(5):
                u=i*high/4
                line(p,[(58,y(u)),(w-36,y(u))],"#315856",1)
                text(p,f"{u:.4g}",1,y(u)-10,49,20,12,quiet,True,RIGHT,True)
            text(p,"输入 / V",58,7,115,30,14,orange,True,LEFT)
            text(p,"电容输出 / V",179,7,148,30,14,mint,True,LEFT)
            text(p,"时间 / ms",w-167,7,131,30,14,white,True,RIGHT)
            vin=[];previous=None
            for t,u,v in self.rows:
                if u!=previous and previous is not None:vin.append((x(t),y(previous)))
                vin.append((x(t),y(u)));previous=u
            line(p,vin,orange,2.5,True)
            line(p,[(x(t),y(v)) for t,u,v in self.rows],mint,2.8)
            t,u,v=self.rows[self.index]
            line(p,[(x(t),45),(x(t),h-31)],white,1,True)
            for value,c in ((u,orange),(v,mint)):disc(p,x(t),y(value),5,c,"#193c3b",1.5)
        finally:p.end()


class JointExperiment(QDialog):
    def __init__(self,parent,home,record):
        super().__init__(parent)
        self.home=home;self.record=record;self.result=None;self.rows=[]
        self.resize(min(960,parent.width()-40),min(685,parent.height()-40))
        self.setWindowTitle("联动仿真   /   跨项目波形")
        l=QVBoxLayout(self);l.setContentsMargins(22,20,22,20);l.setSpacing(10)
        l.addLayout(row(label("联动仿真","title"),None,label("纯软件 · 不连接实物","quiet")))
        sources,sinks=coupling.ports(home,record)
        self.source=QComboBox();self.sink=QComboBox()
        self.source.setAccessibleName("提供输入的模块与端口");self.sink.setAccessibleName("接入的低通输入")
        for box,options in ((self.source,sources),(self.sink,sinks)):
            for key,value in options.items():box.addItem(value,key)
            box.setMaximumWidth(350)
            box.setMinimumWidth(198)
        verified,_=coupling.latest(home,record)
        preferred=verified or record.get("suggested",{})
        for widget,key in ((self.source,"source"),(self.sink,"sink")):
            i=widget.findData(preferred.get(key,""))
            if i>=0:widget.setCurrentIndex(i)
        l.addLayout(row(label("信号源","muted"),self.source,label("→   低通","muted"),self.sink,None))
        self.message=label("","deskText",True)
        self.headline=label("","h2",True)
        l.addWidget(self.headline)
        self.chart=Trace()
        self.slider=QSlider(Qt.Horizontal);self.slider.setAccessibleName("读取采样时刻")
        self.cursor=label("","ok",True)
        self.range=QComboBox()
        self.range.addItems(["完整时序","放大首次上升沿"])
        self.range.setAccessibleName("时间范围")
        l.addWidget(self.chart,1);l.addWidget(self.slider)
        l.addLayout(row(self.cursor,None,self.range))
        self.note=label("","muted",True)
        l.addWidget(self.note);l.addWidget(self.message)
        self.commit=button("保存联动记录",self.commit_run,"primary","check")
        l.addLayout(row(label("保存后随整组导出曲线 CSV。","small",True),None,button("返回",self.reject),self.commit))
        self.source.currentIndexChanged.connect(self.run)
        self.sink.currentIndexChanged.connect(self.run)
        self.range.currentIndexChanged.connect(self.show_trace)
        self.chart.position.connect(self.slider.setValue)
        self.slider.valueChanged.connect(self.read)
        self.run()

    def run(self):
        self.result=None
        self.commit.setEnabled(False)
        self.message.clear()
        self.headline.clear();self.cursor.clear();self.note.clear()
        self.chart.set_rows([]);self.rows=[]
        try:
            self.result=coupling.simulate(self.home,self.record,self.source.currentData(),self.sink.currentData())
            d=self.result
            self.headline.setText(d["summary"])
            self.note.setText(f"等效源内阻 {d['rs_ohm']:.5g} Ω。"+d["detail"])
            self.range.setCurrentIndex(0)
            self.range.setEnabled(bool(d["focus"]))
            self.show_trace()
            self.commit.setEnabled(True)
        except (KeyError,ValueError,TypeError,OSError,IndexError) as error:self.message.setText(str(error))

    def show_trace(self):
        if not self.result:return
        rows=self.result["rows"]
        if self.range.currentIndex() and self.result["focus"]:
            a,b=self.result["focus"]
            rows=[r for r in rows if a<=r[0]<=b]
        self.rows=rows
        self.chart.set_rows(rows)
        self.slider.setRange(0,len(rows)-1)
        focus=self.result["focus"]
        target=focus[0]+self.result["tau_ms"] if focus else rows[len(rows)//2][0]
        self.slider.setValue(min(len(rows)-1,bisect.bisect_left(self.chart.times,target)))
        self.read(self.slider.value())

    def read(self,i):
        if i>=len(self.rows):return
        t,u,v=self.rows[i]
        self.cursor.setText(f"{t:.6g} ms     /     输入 {u:.5g} V     /     输出 {v:.5g} V")
        self.chart.index=i;self.chart.update()

    def commit_run(self):
        if self.result:
            try:coupling.save(self.home,self.record,self.result)
            except Exception as exc:
                self.message.setText(str(exc));return
            self.accept()
