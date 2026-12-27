"""Small native controls for the welcome page and verification timeline."""
from __future__ import annotations

from PySide6.QtWidgets import (QFrame, QWidget, QPlainTextEdit, QPushButton, QSizePolicy, QComboBox,
                               QVBoxLayout, QHBoxLayout, QSlider, QLabel, QScrollArea)
from PySide6.QtCore import Qt, QTimer, Signal, QRectF, QPointF
from PySide6.QtGui import QPainter, QPainterPath, QLinearGradient, QColor, QImage
from .canvas import (rect,text,disc,line,pen,LEFT,RIGHT,TEAL,INK,WHITE,BLACK,BORDER,MUTE,AMBER,init_painter)
from .style import box,label,button,row,svg_icon,mark

SKIN="""
#landing{background:#f4f7f6;}
#paper{background:#ffffff;}
#mast{background:white;border-bottom:1px solid #dfe9e5;}
#kicker{font:700 12px "Segoe UI";color:#168267;letter-spacing:2px;}
#pageHeading{font:700 27px "Microsoft YaHei UI";color:#143930;}
#section{font-size:18px;font-weight:700;color:#1c3735;}
#railMenu{background:#102f30;}
#railText{color:#a9c8bf;font-size:12px;}
#railVer{color:#98bfb7;font:600 11px "Segoe UI";letter-spacing:1px;}
#tip{color:#476e63;font-size:13px;}
#deskText{font-size:15px;color:#213e39;}
#deck{color:#57736c;font-size:14px;}
#answer{font:700 26px "Microsoft YaHei UI";color:#08765e;}
#number{font:600 17px "Segoe UI";color:#248767;}
#bigInput{background:transparent;border:none;padding:0;font-size:16px;color:#142f2c;}
QFrame#promptBox{border:1px solid #99c4b5;border-radius:17px;background:#fff;}
QFrame#darkBand{border-radius:14px;background:#143c3c;}
QFrame#greenBand{border-radius:12px;background:#e6f5ed;}
QFrame#confirmed{border-radius:12px;background:#e6f6f0;border:1px solid #ceeade;}
QFrame#problem{border-radius:13px;background:#fff3e6;border:1px solid #f0dec5;}
QFrame#me{background:#e0f1ec;border-radius:13px;}
#problemText{color:#904513;font-size:14px;}
QPushButton#startChat{background:#55dab0;color:#10382f;font-weight:700;border:0;text-align:left;padding:10px 16px;}
QPushButton#startChat:hover{background:#83ecc9;}
QPushButton#ghost{background:transparent;border:none;text-align:left;color:#afc9c2;padding:5px 7px;font-size:13px;}
QPushButton#ghost:hover{background:#225251;color:white;}
QPushButton#chip{border-radius:8px;padding:6px 11px;font-size:13px;border:0;background:#ecf3f0;color:#365c52;}
QPushButton#chip:hover{background:#d5ebe1;}
QPushButton#chip:checked{color:#08725a;background:#d5efe5;font-weight:700;}
QPushButton#chip:disabled{color:#859c96;background:#f2f5f4;}
QPushButton:focus{outline:1px solid #2a9f84;}
QProgressBar{border-radius:4px;border:0;background:#e9f1ee;height:7px;text-align:center;}
QProgressBar::chunk{border-radius:4px;background:#1b9978;}
QFrame#divider{background:#e5eeeb;}
QSlider::groove:horizontal{height:5px;border-radius:2px;background:#d9e7e1;}
QSlider::sub-page:horizontal{background:#138161;border-radius:2px;}
QSlider::handle:horizontal{background:white;border:2px solid #138161;width:13px;height:13px;margin:-6px 0;border-radius:8px;}
"""

class Entry(QPlainTextEdit):
    submit=Signal()
    def __init__(self):
        super().__init__()
        self.setObjectName("bigInput")
        self.setFixedHeight(65)
        self.setTabChangesFocus(True)
        self.setAccessibleName("输入需求，回车发送，Shift 回车换行")
    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Return,Qt.Key_Enter) and not event.modifiers()&Qt.ShiftModifier:
            self.submit.emit()
        else:super().keyPressEvent(event)


class Preview(QWidget):
    """Original teaching illustrations for the example selector."""
    def __init__(self,kind,path=None):
        super().__init__()
        self.kind=kind
        self.photo=QImage(str(path)) if path else QImage()
        self.setFixedHeight(118)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
    def paintEvent(self,e):
        p=QPainter(self)
        init_painter(p);w=self.width();h=self.height()
        clip=QPainterPath();clip.addRoundedRect(QRectF(0,0,w,h),11,11)
        p.setClipPath(clip)
        if not self.photo.isNull():
            c=self.photo
            ratio=min(w/c.width(),1.18*h/c.height())
            tw,th=c.width()*ratio,c.height()*ratio
            p.setRenderHint(QPainter.SmoothPixmapTransform,True)
            if tw<w:
                edge=(w-tw)/2+.5
                p.drawImage(QRectF(0,(h-th)/2,edge,th),c,QRectF(0,0,1,c.height()))
                p.drawImage(QRectF(w-edge,(h-th)/2,edge,th),c,QRectF(c.width()-1,0,1,c.height()))
            p.drawImage(QRectF((w-tw)/2,(h-th)/2,tw,th),c)
            p.end();return
        dark=self.kind=="rc"
        grad=QLinearGradient(0,0,w,h)
        grad.setColorAt(0,QColor("#173f3d" if dark else "#c9dfdc"))
        grad.setColorAt(1,QColor("#11504b" if dark else "#e1edeb"))
        rect(p,0,0,w,h,grad)
        for x in range(12,w,15):
            for y in range(10,h,15):disc(p,x,y,1,"#4f7bbfa7" if dark else "#88b1a99a")
        if dark:
            import math
            for y in (26,54,82):line(p,[(19,y),(w-20,y)],"#38625b",1)
            line(p,[(21,95),(35,95),(35,20),(w-17,20)],"#e8b84c",1.7,True)
            line(p,[(35+(w-54)*i/100,96-76*(1-math.exp(-i/22))) for i in range(101)],"#67e6b2",3)
            x=35+(w-54)*.22
            line(p,[(x,95),(x,48)],"#71aca4",1.3,True)
            disc(p,x,48,4,"#d5fcda")
            text(p,"τ",x-10,60,20,23,16,"#adeac9",True)
            text(p,"63.2%",x+7,49,50,22,13,"#bde8db",True)
        else:
            dx=w/2-106
            p.translate(dx,0)
            for j,c in enumerate(["#52617d","#eea13e","#329c76"]):
                y=36+j*24
                line(p,[(52,y),(94,y),(107,y-9),(169,y-9)],c,3.5)
                for a in (64,88):disc(p,a,y,2,c)
                rect(p,110,y-13,34,9,"#eed7a3",3,"#b19a6d",1)
                for a,b in [(116,"#875041"),(122,"#44565c"),(128,"#cf5042"),(138,"#cf9d3e")]:rect(p,a,y-13,2,9,b)
            rect(p,13,19,50,83,"#165078",5)
            for i in range(10):
                for a in (17,59):disc(p,a,27+7.2*i,1.7,"#e0b168")
            rect(p,25,44,26,26,"#1f2f38",4)
            rect(p,30,15,16,10,"#dee5e7",1)
            rect(p,154,11,43,95,"#102f34",13)
            for i,c in enumerate(["#f35f54","#ffba47","#58cf9b"]):
                y=30+28*i
                disc(p,175,y,11,c,"#253f43",1)
                disc(p,172,y-3,3,"#8dffffff")
        p.end()


class Chart(QWidget):
    """Scrubbable curve or lane timeline, also keyboard accessible via slider."""
    picked=Signal(int)
    def __init__(self,points,axes=None,outputs=None):
        super().__init__()
        self.points=points;self.axes=axes;self.outputs=outputs or []
        self.index=0
        self.setFixedHeight(191 if not outputs else 54+len(outputs)*40)
        self.setMouseTracking(True)
        self.setAccessibleName("仿真时序" if outputs else "计算曲线")
    def move(self,e):
        left=92 if self.outputs else 74
        f=(e.position().x()-left)/max(1,self.width()-left-25)
        self.picked.emit(min(len(self.points)-1,max(0,round(f*(len(self.points)-1)))))
    def mouseMoveEvent(self,e):self.move(e)
    def mousePressEvent(self,e):self.move(e)
    def paintEvent(self,e):
        p=QPainter(self);init_painter(p);w,h=self.width(),self.height()
        rect(p,0,0,w,h,"#123b3b",12)
        count=len(self.points);left=92 if self.outputs else 74
        a=left;b=w-25
        x=lambda i:a+i*(b-a)/max(1,count-1)
        u=lambda val:a+val*(b-a)
        fmt=lambda v:f"{v:.4g}"
        for i in range(6):
            x0=u(i/5)
            line(p,[(x0,22),(x0,h-29)],"#2c5451",1)
            suffix=(" ms" if self.outputs else "")
            text(p,fmt(self.points[round((count-1)*i/5)][0])+suffix,x0-26,h-28,52,22,11,"#a6d3c3",False,mono=True)
        if self.outputs:
            from .spec import COLORS
            for j,output in enumerate(self.outputs):
                y=19+j*40
                text(p,output["pin"],9,y-4,75,33,13,"#d9efeb",True,mono=True)
                line(p,[(a,y+22),(b,y+22)],"#345956",1)
                pts=[]
                prev=None
                for i,sample in enumerate(self.points):
                    state=bool(sample[3]&(1<<j))
                    if state!=prev or i==count-1:
                        if prev is not None:pts.append((x(i),y+(0 if prev else 22)))
                        pts.append((x(i),y+(0 if state else 22)))
                        prev=state
                line(p,pts,COLORS[output["color"]][1],2.7)
        else:
            high=max(d[1] for d in self.points) or 1
            y=lambda val:h-30-val/high*(h-69)
            for i in range(5):
                val=i/4*high
                line(p,[(a,y(val)),(b,y(val))],"#335e5a",1)
                text(p,fmt(val),3,y(val)-9,a-13,18,11,"#c7e5de",True,RIGHT,True)
            pts=[(x(i),y(v[1])) for i,v in enumerate(self.points)]
            line(p,pts,"#5de7b7",3)
            text(p,self.axes[1],18,3,w/2,27,12,"#b7dcd2",True,LEFT)
            text(p,self.axes[0],w/2,3,w/2-22,27,12,"#b7dcd2",True,RIGHT)
        cx=x(self.index)
        line(p,[(cx,22),(cx,h-27)],"#ffe7a5",1.7,True)
        if not self.outputs:disc(p,cx,y(self.points[self.index][1]),5,"#ffde7e","#123b3b",1.5)
        p.end()


def graph(points,axes=None,definition=None):
    frame,l=box("paper",0,7)
    chart=Chart(points,axes,(definition or {}).get("outputs"))
    tip=label("","ok",True)
    slider=QSlider(Qt.Horizontal)
    slider.setAccessibleName("采样位置")
    slider.setRange(0,len(points)-1)
    def change(idx):
        chart.index=idx
        chart.update()
        d=points[idx]
        if definition:
            active="、".join(f"D{i+1}" for i,_ in enumerate(definition["outputs"]) if d[3]&(1<<i)) or "全灭"
            tip.setText(f'{d[0]} ms   /   {definition["states"][d[1]]["label"]}   /   输入 {d[2]}   /   {active}')
        else:tip.setText(f"{axes[0]}   {d[0]:.5g}       {axes[1]}   {d[1]:.5g}")
    slider.valueChanged.connect(change)
    chart.picked.connect(slider.setValue)
    slider.setValue(len(points)//5)
    change(slider.value())
    l.addWidget(chart);l.addWidget(slider);l.addWidget(tip)
    return frame


def truth_table(rows):
    from PySide6.QtWidgets import QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView
    t=QTableWidget(len(rows)-1,len(rows[0]))
    t.setAccessibleName("逻辑组合输入与输出")
    t.setHorizontalHeaderLabels(rows[0])
    t.setVerticalHeaderLabels([str(i) for i in range(len(rows)-1)])
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setStyleSheet("QTableWidget{background:white;color:#234943;gridline-color:#dfe9e6;} QHeaderView::section{background:#e7f3ef;color:#176654;padding:5px;border:0;}")
    for i,r in enumerate(rows[1:]):
        for j,v in enumerate(r):
            cell=QTableWidgetItem(str(v));cell.setTextAlignment(Qt.AlignCenter)
            if j==len(r)-1:
                cell.setBackground(QColor("#d6f7e9" if v else "#f4f6f5"))
                cell.setForeground(QColor("#096b51" if v else "#657b73"))
            t.setItem(i,j,cell)
    t.setFixedHeight(41+min(10,len(rows)-1)*31)
    return t
