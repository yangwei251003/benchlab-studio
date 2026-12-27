"""Interactive instrument panels. Device independent geometry is also used by print."""
from __future__ import annotations
import math
from PySide6.QtCore import Qt,QPointF,QRectF,QSizeF,Signal,QEvent,QTimer
from PySide6.QtGui import (QColor,QFont,QFontMetricsF,QImage,QPainter,QPainterPath,
    QPen,QBrush,QPolygonF,QTransform,QLinearGradient,QKeySequence)
from PySide6.QtWidgets import QWidget,QToolTip,QSizePolicy
from .assembly import TYPES,color
from .workspace import read_json

INK='#193735'; MUTE='#536e6b'; TEAL='#08785f'; TEAL2='#0ca683'
ICE='#f4f8f7'; BLACK='#132d32'; WHITE='#ffffff'; BORDER='#d7e5e1'
AMBER='#bd6606';RED='#c13b3c';BLUE='#2562b1'
MID=Qt.AlignCenter;LEFT=Qt.AlignLeft|Qt.AlignVCenter;RIGHT=Qt.AlignRight|Qt.AlignVCenter
def pen(c,w,dash=False):
    p=QPen(QColor(c),w,Qt.DashLine if dash else Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin)
    return p
def rect(p,x,y,w,h,c,r=0,edge=None,width=1):
    p.setBrush(QBrush(c) if isinstance(c,QLinearGradient) else QColor(c) if c else Qt.NoBrush)
    p.setPen(pen(edge,width) if edge else Qt.NoPen);a=QRectF(x,y,w,h)
    if r:p.drawRoundedRect(a,r,r)
    else:p.drawRect(a)
    return a
def disc(p,x,y,r,c,edge='',width=1):
    p.setBrush(QColor(c) if c else Qt.NoBrush);p.setPen(pen(edge,width) if edge else Qt.NoPen)
    p.drawEllipse(QPointF(x,y),r,r)
def line(p,points,c,w=2,dash=False):
    p.setBrush(Qt.NoBrush);p.setPen(pen(c,w,dash))
    p.drawPolyline(QPolygonF([QPointF(*v) for v in points]))
def text(p,value,x,y,w,h,size=16,col=INK,bold=False,align=MID,mono=False,wrap=False):
    f=QFont('Consolas' if mono else 'Microsoft YaHei UI');f.setPixelSize(max(5,int(size)))
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    if not wrap:
        fm=QFontMetricsF(f)
        if fm.horizontalAdvance(str(value))>w-1:
            f.setPixelSize(max(6,int(size*(w-1)/fm.horizontalAdvance(str(value)))))
    p.setFont(f);p.setPen(QColor(col))
    p.drawText(QRectF(x,y,w,h),int(align)|(int(Qt.TextWordWrap) if wrap else 0),str(value))
def init_painter(p):
    p.setRenderHints(QPainter.Antialiasing|QPainter.TextAntialiasing|QPainter.SmoothPixmapTransform)
def draw_grid(p,w,h,step=28):
    rect(p,0,0,w,h,'#f6f9f8')
    p.setPen(pen('#dbe7e3',2.2))
    p.drawPoints([QPointF(x,y) for y in range(15,int(h),step) for x in range(15,int(w),step)])
def poly(p,pts,c):
    p.setBrush(QColor(c));p.setPen(Qt.NoPen);p.drawPolygon(QPolygonF([QPointF(*xy) for xy in pts]))
class BoardCanvas(QWidget):
    tapped=Signal(str,object)
    zoomed=Signal(int)
    def __init__(self):
        super().__init__()
        self.cw,self.ch=1180,720
        self.setMinimumSize(180,180);self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        self.setFocusPolicy(Qt.StrongFocus);self.setMouseTracking(True)
        self.start=self.last=None;self.moved=False;self.offset=QPointF()
        self.z=1.;self.hover=None;self.hits=[];self.bg=ICE;self.cursor_key=-1
        self.setAccessibleName('交互图纸。滚轮缩放，按住拖动，双击复位。键盘用左右选择，回车查看。')
    def hit(self,rect,kind,value,tip=''):
        self.hits.append((rect,kind,value,tip))
    def get(self,pt):
        a=self.transform().inverted()[0].map(pt)
        for h in reversed(self.hits):
            if h[0].contains(a):return h
    def transform(self):
        t=QTransform()
        scale=min(self.width()/self.cw,self.height()/self.ch)*self.z
        t.translate(self.width()/2+self.offset.x(),self.height()/2+self.offset.y())
        t.scale(scale,scale);t.translate(-self.cw/2,-self.ch/2)
        return t
    def restrict(self):
        scale=min(self.width()/self.cw,self.height()/self.ch)*self.z
        def bound(v,delta):return min(max(v,-max(delta,0)),max(delta,0))
        self.offset=QPointF(bound(self.offset.x(),(self.cw*scale-self.width())*.5),bound(self.offset.y(),(self.ch*scale-self.height())*.5))
    def fit(self):
        self.offset=QPointF();self.z=1.;self.hover=None;self.cursor_key=-1;self.update();self.zoomed.emit(100)
    def zoom(self,k,point=None):
        cur=self.z
        self.z=max(1.,min(self.z*k,7.))
        at=point-QPointF(self.width()/2,self.height()/2) if point is not None else QPointF()
        self.offset=at-(at-self.offset)*(self.z/cur)
        self.restrict();self.zoomed.emit(round(self.z*100));self.update()
    def wheelEvent(self,e):
        ticks=e.angleDelta().y()/120 or e.pixelDelta().y()/60
        self.zoom(1.17**min(3,max(-3,ticks)),e.position());e.accept()
    def mousePressEvent(self,e):
        if e.button() in (Qt.LeftButton,Qt.MiddleButton):
            self.start=self.last=e.position();self.moved=False
    def mouseMoveEvent(self,e):
        if self.start is not None and e.buttons():
            if (e.position()-self.start).manhattanLength()>4:self.moved=True
            if self.moved:
                self.offset+=e.position()-self.last;self.restrict()
                self.setCursor(Qt.ClosedHandCursor);self.update()
            self.last=e.position()
        else:
            h=self.get(e.position())
            self.setCursor(Qt.PointingHandCursor if h else Qt.OpenHandCursor if self.z>1 else Qt.ArrowCursor)
            val=h[1:3] if h else None
            if val!=self.hover:self.hover=val;self.update()
    def event(self,e):
        if e.type()==QEvent.ToolTip:
            h=self.get(e.pos())
            if h and h[3]:QToolTip.showText(e.globalPos(),h[3],self)
            else:QToolTip.hideText()
            return True
        return super().event(e)
    def mouseReleaseEvent(self,e):
        if self.start is not None and not self.moved and e.button()==Qt.LeftButton:
            h=self.get(e.position())
            if h:self.tapped.emit(h[1],h[2])
        self.start=self.last=None
        self.unsetCursor()
    def mouseDoubleClickEvent(self,e):
        self.start=self.last=None;self.fit()
    def leaveEvent(self,e):
        self.hover=None;self.update()
    def keyPressEvent(self,e):
        key=e.key()
        if key in (Qt.Key_Equal,Qt.Key_Plus):self.zoom(1.25)
        elif key==Qt.Key_Minus:self.zoom(.8)
        elif key in (Qt.Key_0,Qt.Key_Home):self.fit()
        elif key in (Qt.Key_Left,Qt.Key_Right) and self.hits:
            self.cursor_key=(self.cursor_key+(1 if key==Qt.Key_Right else -1))%len(self.hits)
            self.hover=self.hits[self.cursor_key][1:3];self.update()
        elif key in (Qt.Key_Return,Qt.Key_Space) and self.hover:self.tapped.emit(*self.hover)
        else:super().keyPressEvent(e)
    def paintEvent(self,e):
        p=QPainter(self)
        try:
            init_painter(p);p.fillRect(self.rect(),QColor(self.bg))
            self.restrict();p.setTransform(self.transform());self.hits=[]
            area=QPainterPath();area.addRoundedRect(QRectF(0,0,self.cw,self.ch),15,15)
            p.setClipPath(area)
            self.scene(p)
        finally:p.end()
    def picture(self,width=1950):
        target=QImage(width,round(width*self.ch/self.cw),QImage.Format_RGB32)
        target.fill(QColor(self.bg))
        p=QPainter(target)
        prev,self.hits,self.hover=(self.hits,self.hover),[],None
        try:
            init_painter(p);p.scale(width/self.cw,width/self.cw);self.scene(p)
        finally:
            p.end();self.hits,self.hover=prev
        return target
    def scene(self,p):pass

class Exterior(BoardCanvas):
    # Callouts fan out on each side of the machine. Positions correspond to
    # true projected 3-D coordinates, except for surfaces obscured in this view.
    MARKS={
      ('agv','hero'):([('pallet',115),('stop',284),('fuse',449),('motorR',670)],
                      [('lift',240),('drive',396),('panel',520),('range',685)]),
      ('agv','detail'):([('key',50),('display',137),('power',224),('stop',311),('weight',389),('fuse',486),('low',573),('high',660),('motorR',747)],
                        [('motorL',74),('drive',199),('cap',315),('filter',430),('panel',562),('host',700)]),
      ('agv','under'):([('motorR',149)],[('line',310),('motorL',666)]),
      ('tag','hero'):([('host',235),('power',509)],[('link',145),('tag',388),('panel',614)]),
      ('tag','detail'):([('panel',144),('pull',487)],[('tag',234),('cap',622)])}
    def __init__(self,model):
        super().__init__()
        self.model=model;self.v='bb';self.angle='hero';self.selected=''
        from .visual import definition
        self.definition=definition(model)
        self.cw,self.ch=1200,(max(804,95+89*math.ceil(len(model.modules)/2)) if not self.definition and model.kind=='generic' else 804);self.show_names=True;self.bg='#f2f6f5'
        self.load()
    def load(self):
        base=self.model.path/'views'/(self.v+'-'+self.angle)
        self.img=QImage(str(base.with_suffix('.png')))
        self.spots=read_json(base.with_suffix('.json'),{})
        if self.model.kind=='agv' and self.angle=='hero':
            self.spots['lift']=[.564,.436]
            self.spots['drive']=[.611,.602]
        self.fit()
    def scene(self,p):
        if self.definition:
            from .visual import exterior
            return exterior(self,p,self.definition)
        if self.img.isNull():return self.generic(p)
        p.drawImage(QRectF(0,0,self.cw,self.ch),self.img)
        if not self.show_names:return
        sides=self.MARKS.get((self.model.kind,self.angle),([],[]))
        markers=[]
        for side,labels in enumerate(sides):
            for key,cy in labels:
                if key not in self.spots or key not in self.model.modules:continue
                sx,sy=self.spots[key];ax=sx*self.cw;ay=sy*self.ch
                if not 0<ax<self.cw or not 0<ay<self.ch:continue
                w=172;x=self.cw-w-19 if side else 19
                b=x if side else x+w
                alive=key==self.selected or self.hover==('mod',key)
                c=TEAL if alive else '#3d5553'
                path=QPainterPath(QPointF(b,cy));delta=ax-b
                path.cubicTo(b+.34*delta,cy,b+.54*delta,ay,ax,ay)
                p.setBrush(Qt.NoBrush)
                p.setPen(pen('#dcffffff',6 if alive else 4));p.drawPath(path)
                p.setPen(pen(c,3.4 if alive else 1.85));p.drawPath(path)
                markers.append((key,x,cy,ax,ay,w,alive))
        for key,x,cy,ax,ay,w,alive in markers:
            num=list(self.model.modules).index(key)+1
            a=rect(p,x,cy-26,w,52,TEAL if alive else '#f9ffffff',12,'#bdcecb' if not alive else TEAL,1.3)
            text(p,f'{num:02}',x+8,cy-17,36,34,19,'#bbffda' if alive else TEAL,True,mono=True)
            text(p,self.model.title(key,self.v),x+50,cy-19,w-59,38,22,WHITE if alive else INK,True,LEFT)
            disc(p,ax,ay,11 if alive else 8,TEAL if alive else BLACK,WHITE,3.4)
            if alive:disc(p,ax,ay,18,None,'#deffffff',2.2)
            tip=self.model.modules[key]['title']+'\n'+self.model.modules[key]['role']
            self.hit(a,'mod',key,tip);self.hit(QRectF(ax-20,ay-20,40,40),'mod',key,tip)
        if self.selected in self.spots and not any(m[0]==self.selected for m in markers):
            ax,ay=self.spots[self.selected]
            disc(p,ax*1200,ay*804,16,TEAL,WHITE,5)
    def generic(self,p):
        draw_grid(p,self.cw,self.ch)
        text(p,'模块与作用',35,25,450,44,32,INK,True,LEFT)
        entries=list(self.model.modules.items())
        for i,(key,m) in enumerate(entries):
            x=33+574*(i%2);y=80+89*(i//2)
            hi=self.selected==key or self.hover==('mod',key)
            self.hit(rect(p,x,y,555,79,'#e2f5ed' if hi else WHITE,12,TEAL if hi else BORDER,2),'mod',key,m['role'])
            text(p,m['title'],x+15,y+4,520,33,22,INK,True,LEFT)
            text(p,m['role'][:28],x+15,y+38,520,31,17,MUTE,False,LEFT)
class Drawing(BoardCanvas):
    """Read the actual exported SVG. Disable navigation whenever source and preview diverge."""
    def __init__(self):
        super().__init__()
        self.svg=None;self.clicks=[];self.bg='#f9fbfa'
        self.setMinimumHeight(335)
    def load(self,path,model=None):
        from PySide6.QtSvg import QSvgRenderer
        from .board import schematic_map,schematic,board_svg
        self.svg=QSvgRenderer(str(path))
        if not self.svg.isValid():raise ValueError('预览文件不完整，请重新生成')
        self.cw=self.svg.defaultSize().width()
        self.ch=self.svg.defaultSize().height()
        self.clicks=[];self.fit()
        if not model:return
        raw=path.read_text(encoding='utf-8-sig')
        if path.name=='schematic.svg' and raw==schematic(model.pcb):
            for net,pin,x,y,w,h in schematic_map(model.pcb)[-1]:
                self.clicks.append((QRectF(x,y,w,h),net,pin))
        elif path.name=='pcb.svg' and raw==board_svg(model.pcb,model.contacts,model.traces):
            dx=self.cw/model.pcb['size'][0];dy=self.ch/model.pcb['size'][1]
            for net,x,y,drill,ref,i in model.contacts:
                self.clicks.append((QRectF((x-1)*dx,(y-1)*dy,dx*2,dy*2),net,ref+'.'+str(i)))
    def scene(self,p):
        if not self.svg:return
        self.svg.render(p,QRectF(0,0,self.cw,self.ch))
        for box,net,pin in self.clicks:
            self.hit(box,'net',net,pin+'    ·    '+net+'    点击追线')
            if self.hover==('net',net):
                p.setBrush(QColor('#4047eab9'))
                p.setPen(pen(TEAL,max(2,self.cw/400)))
                p.drawRoundedRect(box,6,6)
