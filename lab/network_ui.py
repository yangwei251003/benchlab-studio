"""Branch selection, node tracing, and a new local calculation with edited values."""
from __future__ import annotations

from PySide6.QtCore import Qt,Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget,QComboBox,QDoubleSpinBox,QVBoxLayout,QScrollArea,QFrame

from .canvas import init_painter,INK,TEAL,MUTE,WHITE,LEFT,RIGHT,rect,text,disc,line,poly
from .resistive import question
from .style import row,label,button


class Network(QWidget):
    chosen=Signal(int)

    def __init__(self,model):
        super().__init__()
        self.model=model
        self.branches=model["branches"]
        self.nodes=list(model["volts"])
        self.picked=0
        self.focus=None
        self.setAccessibleName("电阻网络。点节点查支路，点支路或用上下键选电阻。实心点相连。")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(max(480,350+62*(len(self.nodes)-1)))
        self.setFixedHeight(68+len(self.branches)*40+34)

    def rail(self,idx):
        return 166+(self.width()-350)*idx/(len(self.nodes)-1)

    def select(self,i):
        if 0<=i<len(self.branches):
            self.picked=i
            self.focus=None
            self.update()

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Up,Qt.Key_Down):
            step=1 if event.key()==Qt.Key_Down else -1
            self.select((self.picked+step)%len(self.branches))
            self.chosen.emit(self.picked)
        else:super().keyPressEvent(event)

    def mousePressEvent(self,event):
        if event.button()!=Qt.LeftButton:return
        x,y=event.position().x(),event.position().y()
        if y<66 and 142<=x<=self.width()-150:
            node=min(range(len(self.nodes)),key=lambda i:abs(self.rail(i)-x))
            name=self.nodes[node]
            self.focus=name if name!=self.focus else None
            self.update()
        elif 66<=y<66+len(self.branches)*40:
            self.select(int((y-66)//40))
            self.chosen.emit(self.picked)
        self.setFocus()

    def paintEvent(self,event):
        p=QPainter(self)
        try:
            init_painter(p)
            w,h=self.width(),self.height()
            rect(p,0,0,w,h,"#f4f8f7",12)
            rect(p,0,0,w,62,"#123c3c",10)
            text(p,"支路    /    Ω",15,10,117,42,14,"#c7ede3",True,LEFT)
            text(p,"mA",w-154,10,64,42,15,"#f9dd9f",True,RIGHT,True)
            text(p,"mW",w-79,10,62,42,15,"#c7ede3",True,RIGHT,True)
            for j in range(len(self.branches)):
                if j%2:rect(p,4,67+40*j,w-8,38,"#e9f1ee",6)
                if not self.focus and j==self.picked:
                    rect(p,4,67+40*j,w-8,38,"#d2f5e9",6)
            spacing=self.rail(1)-self.rail(0)
            for n,tag in enumerate(self.nodes):
                x=self.rail(n)
                match=self.focus==tag
                wide=min(78,max(25,spacing-3))
                col="#ffcd7a" if tag=="VCC" else "#b4c7c9" if tag=="GND" else "#7decca"
                if match:rect(p,x-wide/2,3,wide,55,"#236958",9)
                text(p,tag,x-wide/2,6,wide,24,15,col,True,mono=True)
                text(p,f"{self.model['volts'][tag]:.4g} V",x-wide/2,30,wide,25,13,WHITE)
                line(p,[(x,62),(x,h-33)],TEAL if match else "#b4cbc5",2 if match else 1.3)
            for i,branch in enumerate(self.branches):
                name,a,b,ohm,drop,ma,mw=branch
                picked=self.focus in (a,b) if self.focus else i==self.picked
                col=TEAL if picked else "#436966"
                if self.focus and not picked:col="#8fa7a2"
                y=86+40*i
                text(p,name,14,y-16,41,32,15,col,True,LEFT,True)
                text(p,f"{ohm:.6g}",55,y-16,76,32,15,col,True,RIGHT,True)
                text(p,f"{ma:.5g}",w-157,y-16,67,32,15,"#965006" if picked else col,True,RIGHT,True)
                text(p,f"{mw:.5g}",w-81,y-16,64,32,15,col,True,RIGHT,True)
                a0,b0=self.rail(self.nodes.index(a)),self.rail(self.nodes.index(b))
                ls,rs=sorted((a0,b0))
                # A non-tapped crossing is shown as a bridge with a white gap.
                line(p,[(ls,y),(rs,y)],WHITE,7)
                line(p,[(ls,y),(rs,y)],col,3 if picked else 2)
                for x in (ls,rs):disc(p,x,y,5,col,WHITE,1.5)
                gap=min(44,spacing*.57)
                mid=(rs+ls)/2
                if any(abs(mid-self.rail(j))<1 for j in range(len(self.nodes))):mid-=spacing/2
                rect(p,mid-gap/2,y-9,gap,18,TEAL if picked else WHITE,3,col,2)
                if ma and gap>=15:
                    d=1 if (a0<b0)==(ma>0) else -1
                    poly(p,[(mid+d*5,y),(mid-d*4,y-5),(mid-d*4,y+5)],WHITE if picked else col)
            note="点击节点追线，实心点相连。箭头为实际电流方向，正负号按输入端点顺序。"
            if self.focus:
                names="、".join(r[0] for r in self.branches if self.focus in r[1:3])
                note=f"{self.focus}    {self.model['volts'][self.focus]:.6g} V      /      相连支路    {names}"
            text(p,note,15,h-32,w-30,29,12,MUTE,False,LEFT)
        finally:p.end()


class NumberBox(QDoubleSpinBox):
    def textFromValue(self,value):
        return f"{value:.6f}".rstrip("0").rstrip(".")


class NetworkPanel(QWidget):
    def __init__(self,model,run):
        super().__init__()
        self.model=model
        self.run=run
        l=QVBoxLayout(self)
        l.setContentsMargins(0,1,0,0)
        l.setSpacing(7)
        self.map=Network(model)
        if len(self.map.nodes)>5:
            scroller=QScrollArea()
            scroller.setFrameShape(QFrame.NoFrame)
            scroller.setWidgetResizable(True)
            scroller.setFixedHeight(self.map.height()+23)
            scroller.setWidget(self.map)
            l.addWidget(scroller)
        else:l.addWidget(self.map)
        self.reading=label("","h3",True);l.addWidget(self.reading)
        self.branch=QComboBox();self.branch.setAccessibleName("支路编号")
        for part in model["branches"]:self.branch.addItem(part[0])
        self.ohm=NumberBox();self.ohm.setDecimals(6);self.ohm.setRange(1,1e8)
        self.ohm.setAccessibleName("当前电阻值，欧姆");self.ohm.setSuffix(" Ω")
        self.source=NumberBox();self.source.setDecimals(6);self.source.setRange(.1,24);self.source.setSingleStep(.1)
        self.source.setAccessibleName("计算电压，伏");self.source.setSuffix(" V")
        self.source.setValue(model["volts"]["VCC"])
        self.repeat=button("本地复算",self.recalculate,"primary","play")
        l.addLayout(row(label("电源","muted"),self.source,self.branch,self.ohm,self.repeat,None))
        self.changed(0)
        self.map.chosen.connect(self.branch.setCurrentIndex)
        self.branch.currentIndexChanged.connect(self.changed)
        self.ohm.valueChanged.connect(self.around)
        self.source.valueChanged.connect(self.around)

    def around(self):
        index=self.branch.currentIndex()
        old=self.model["branches"][index][3]
        changed=(abs(self.ohm.value()-old)>5e-7 or abs(self.source.value()-self.model["volts"]["VCC"])>5e-7)
        self.repeat.setText("按新值复算" if changed else "本地复算")
        self.repeat.setToolTip("把本次输入与结果保存在当前对话，不调用模型。")

    def changed(self,i):
        self.map.select(i)
        name,a,b,r,v,ma,power=self.model["branches"][i]
        self.reading.setText(f"{name}    {a} → {b}       压降 {v:.6g} V     /     电流 {ma:.6g} mA     /     功率 {power:.6g} mW")
        self.ohm.setValue(r)
        self.ohm.setSingleStep(max(.000001,r/10))
        self.around()

    def recalculate(self):
        self.run(question(self.model,self.source.value(),self.branch.currentText(),self.ohm.value()))
