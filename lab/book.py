"""Local PDF sheets. UI rendering and printed pin map share the same graph."""
import math,json,datetime,os
from .pdf_links import add_navigation
from .canvas import *
from .diagram import Topology,AssemblyCanvas
from .mechanics import Mechanics,side_markers,span,vert
from .assembly import cost,fmt,ident,mkey
from .agv import TABS,MARK,TRACK,TAB_WIDTH,BAR,YC,R
from .hardware import stamp
from .workspace import read_json
from PySide6.QtGui import QPageLayout,QPageSize,QPdfWriter
from PySide6.QtCore import QMarginsF
from pathlib import Path
from .fsops import replace_file

class Pages:
    # 254 dpi = 10 units/mm, virtual page 1485 × 1050, 5 units/mm.
    def __init__(self,path,title):
        self.path=Path(path)
        self.path.parent.mkdir(exist_ok=True,parents=True)
        self.tmp=self.path.with_suffix('.'+stamp()+'.tmp')
        self.writer=w=QPdfWriter(str(self.tmp));self.title=title
        w.setTitle(title);w.setCreator('BenchLab Studio 3')
        w.setResolution(254)
        layout=QPageLayout(QPageSize(QPageSize.A4),QPageLayout.Landscape,QMarginsF(0,0,0,0),QPageLayout.Millimeter)
        layout.setMode(QPageLayout.FullPageMode);w.setPageLayout(layout)
        self.n=0;self.p=QPainter(w)
        self.toc=[];self.links=[];self.targets={}
        if not self.p.isActive():raise ValueError('无法创建 PDF')
    def page(self,title,section='',footer='请在断电状态下接线，实物丝印与规格优先。'):
        if self.n:
            self.p.restore()
            if not self.writer.newPage():raise ValueError('无法写入 PDF 下一页')
        self.n+=1
        self.toc.append([1,title+'    '+section,self.n])
        p=self.p;p.save();p.scale(2,2);init_painter(p)
        rect(p,48,43,12,48,TEAL,5)
        text(p,title,79,34,getattr(self,"title_width",889),61,33,INK,True,LEFT)
        text(p,section,955,37,481,54,20,TEAL,True,RIGHT)
        line(p,[(48,111),(1436,111)],BORDER)
        line(p,[(48,960),(1436,960)],BORDER)
        text(p,'BenchLab   /   '+self.title,49,969,480,42,17,TEAL,True,LEFT)
        text(p,footer,531,969,814,42,16,MUTE,False,RIGHT)
        text(p,'%02d'%self.n,1350,963,85,49,23,INK,True,RIGHT,True)
        return p
    def diagram(self,c,x=54,y=127,w=1377,h=820):
        p=self.p;p.save()
        k=min(w/c.cw,h/c.ch)
        tx=x+(w-c.cw*k)/2;ty=y+(h-c.ch*k)/2;p.translate(tx,ty)
        p.scale(k,k);c.hits=[];c.scene(p);p.restore()
        for box,kind,key,_ in c.hits:
            if kind not in ('step','mod','net'):continue
            if kind=='net' and isinstance(c,Topology) and c.mode!='nets':continue
            a=QRectF(tx+k*box.x(),ty+k*box.y(),k*box.width(),k*box.height())
            self.link(a,(kind,key))
    def link(self,a,key):
        self.links.append((self.n-1,(a.left(),a.top(),a.right(),a.bottom()),key))
    def mark(self,key,y=0):
        self.targets.setdefault(key,(self.n-1,y))
    def finish(self):
        self.p.restore();self.p.end();self.p=None;self.writer=None
        # PDF points from our 5 units / mm. Use the actual hit boxes used by
        # the widget, including the two ends of bridges and resistors.
        scale=72/(25.4*5)
        links=[]
        for src,box,key in self.links:
            if key not in self.targets:continue
            dst,y=self.targets[key]
            links.append((src,tuple(v*scale for v in box),dst,y*scale))
        add_navigation(self.tmp,self.toc,links)
        replace_file(self.tmp,self.path)
        return self.path
def item(p,x,y,w,title,descr,height=104):
    rect(p,x,y,w,height,'#f2f7f5',12)
    text(p,title,x+16,y+6,w-32,31,20,TEAL,True,LEFT)
    text(p,descr,x+16,y+38,w-32,height-42,18,INK,False,LEFT,False,True)
def chunks(values,size):
    return [values[i:i+size] for i in range(0,len(values),size)]

def make_book(m,v,dest=None,*,album=None):
    title=read_json(m.path/'project.json')['name'];kind=TYPES[v]
    now=datetime.datetime.now().strftime('%Y-%m-%d')
    path=dest or m.path/'exports'/(kind+'装配图册-'+stamp()+'.pdf')
    book=album or Pages(path,title+'    /    '+kind)
    b=m.budget;active=m.active(v)
    e=Exterior(m);e.v=v;e.load()
    p=book.page(title,kind+'版    /    装配图册     '+now,'设计与软件验证资料，接线前请核对具体板卡、封装和参数。')
    book.diagram(e,44,147,1001,678)
    rect(p,1060,145,376,669,'#133c3c',15)
    text(p,kind+'版  /  预计补购',1088,174,319,52,22,'#d5f1e5',True,LEFT)
    text(p,cost(b.total(v)) if b.prices else '待估算',1088,222,319,72,42,'#b7ffde',True,LEFT)
    text(p,'全套  '+cost(b.total(v,False)),1088,290,318,39,19,'#b5d3cc',False,LEFT)
    line(p,[(1088,351),(1404,351)],'#3b6460')
    goal=read_json(m.path/'project.json')['goal']
    text(p,goal[:95],1088,361,318,181,19,WHITE,False,LEFT,False,True)
    for i,(k,a) in enumerate([('装配步骤',len(active)),('模块与部件',len(m.modules)),('系统网络',len(m.by_net)),('PCB 焊盘',len(m.contacts))]):
        y=550+58*i
        text(p,k,1088,y,206,45,19,'#bddecf',False,LEFT);text(p,a,1301,y,85,45,26,WHITE,True,RIGHT)
    text(p,'装配顺序     核对物料   →   断电接线   →   软件自检   →   分段上电   →   实物验收',58,848,1340,47,23,INK,True,LEFT)
    text(p,'外观图为设计示意，线束简化。请以端点表为准。图纸版本  '+m.key[:12]+'   ·   点外观标注查部件，点引脚表查接线。',58,899,1347,45,18,MUTE,False,LEFT)
    for a,heading in ([('detail','拆盖与核心部件'),('under','车底与循迹探头')] if m.kind=='agv' else [('detail','元件近景')]):
        e.angle=a;e.load()
        if e.img.isNull() and not e.definition:continue
        p=book.page(heading,kind+'版    /    装配示意','按行驶方向辨认左右。装配图仅用于认识结构。' if m.kind=='agv' else '按 DS18B20+ 手册核对 TO-92 平面与引脚。' if m.kind=='tag' else '按器件资料核对方向、尺寸和引脚。')
        book.diagram(e)
    for j,keys in enumerate(chunks(list(m.modules),10)):
        p=book.page('部件作用与确认方法',kind+f'版    /    模块 {j+1}')
        for k,key in enumerate(keys):
            info=m.modules[key];x=50+700*(k//5);y=135+162*(k%5)
            book.mark(('mod',key),y-23)
            rect(p,x,y,681,152,ICE,14)
            text(p,'%02d    '%(list(m.modules).index(key)+1)+info['title'],x+19,y+7,645,35,21,TEAL,True,LEFT)
            text(p,info['role'],x+19,y+43,645,48,18,INK,False,LEFT,False,True)
            text(p,info['check'],x+19,y+94,645,50,17,MUTE,False,LEFT,False,True)
    t=Topology(m);t.v=v
    p=book.page('接线总览',kind+'版    /    功能分区','引脚按功能重排。电源与地、可选和条件连接请对照逐线清单。')
    book.diagram(t)
    t.use('nets')
    p=book.page('网络与引脚',kind+'版    /    信号路径','较长的网络在逐线清单展开。颜色仅用于识图。')
    book.diagram(t)
    if m.kind=='agv':
        t.use('harness')
        p=book.page('全车布线',kind+'版    /    按孔位找线号','点线号查两端，点逐线清单的序号可返回。带两个孔的线及元件只装一次。')
        book.mark('harness')
        book.diagram(t)
    c=AssemblyCanvas(m);c.v=v
    p=book.page('孔位定位' if v=='bb' else '焊盘定位',kind+'版    /    元件面','电机与舵机电源走独立线束。' if m.kind=='agv' else '3.3 V 供电，单标签。' if m.kind=='tag' else '断电核对供电顺序、额定电压与公共地。')
    book.diagram(c)
    for pg,ids in enumerate(chunks(active,12)):
        p=book.page('逐线清单     %02d – %02d'%(active.index(ids[0])+1,active.index(ids[-1])+1),kind+f'版    /    共 {len(active)} 步','“下载”为接探针时使用。“按需”必须先确认参考电压脚为输入。')
        cols=[48,161,302,602,910,1437]
        rect(p,48,136,1389,46,'#163e3e',7)
        for i,t in enumerate(['核对','网络','端点 ①','端点 ②','操作与注意事项']):
            text(p,t,cols[i]+9,137,cols[i+1]-cols[i]-18,42,19,WHITE,True,LEFT)
        for j,i in enumerate(ids):
            y=186+j*63;w=m.lines[i]
            book.mark(('step',i),y-9)
            for name in (w['net'],w.get('other')):
                if name:book.mark(('net',name),y-9)
            book.link(QRectF(48,y,110,61),'harness')
            if not j%2:rect(p,48,y,1389,62,ICE)
            rect(p,60,y+20,21,21,None,3,MUTE,1.7)
            text(p,'%02d'%(active.index(i)+1),91,y,66,62,19,MUTE,True,LEFT,True)
            text(p,w['net'],169,y,123,62,19,color(w['net']),True,LEFT,True)
            for k in (0,1):
                port=w[['src','dst'][k]]
                text(p,m.display(port,v,True),cols[k+2]+8,y,cols[k+3]-cols[k+2]-15,62,20,INK,True,LEFT)
            text(p,w['op']+'  ·  '+w['tip'],918,y+2,503,58,16,MUTE,False,LEFT,False,True)
    if m.kind=='agv':
        mech=Mechanics()
        for i,tit in enumerate(['轨道与站点定位','侧标和循迹板方向','货架、货盘与升降行程']):
            p=book.page(tit,'共用结构    /    单位 mm','本页为尺寸说明。实际放样请用另附的 1∶1 模板。')
            mech.select(i);book.diagram(mech)
    for j,items in enumerate(chunks(b.rows(v),10)):
        p=book.page('材料与预算    /    '+str(j+1),kind+'版    /    补购 '+cost(b.total(v)),'估算按人民币计，运费以清单为准。点击工作台材料行查看来源与采购链接。')
        for k,r in enumerate(items):
            y=135+k*81;lo,hi=b.unit(r)
            rect(p,48,y,1389,77,ICE if k%2==0 else WHITE,9)
            text(p,'已备' if b.stock(r) else '待购',60,y,85,75,19,TEAL if b.stock(r) else AMBER,True,LEFT)
            text(p,r['item']+'  × '+str(r['qty']),154,y+3,385,38,20,INK,True,LEFT)
            text(p,r['spec'],154,y+40,523,31,17,MUTE,False,LEFT)
            text(p,cost((lo*r['qty'],hi*r['qty'])),592,y+4,251,37,22,INK,True,LEFT)
            text(p,'实际单价' if ident(r) in b.overrides else r['source'],692,y+40,187,30,15,TEAL,False,LEFT)
            text(p,r['note'],900,y+2,527,72,17,MUTE,False,LEFT,False,True)
    if album is None:return book.finish()
def templates(out):
    book=Pages(out,'002    /    A4 原尺寸放样')
    def header(title):
        p=book.page(title,'A4 横向    /    原尺寸 100%    /    mm','关闭适应纸张。先量校准线，尺上距离应为 100 mm，偏差超过 0.5 mm 请重新设置。')
        line(p,[(90,899),(590,899)],'#000000',2)
        for i in range(11):line(p,[(90+i*50,891),(90+i*50,910)],BLACK,2)
        text(p,'100 mm 校准线',630,873,394,49,21,INK,True,LEFT)
        return p
    for name,words,coords in [('H','先左后右','635, 285'),('A','左侧','1225, 285'),('B','右侧','920, 815')]:
        p=header(name+' 站   /   '+words+'短标')
        text(p,'沿行驶方向放置，B 站整页旋转 180°。将上下轴心刻度对准 ('+coords+')。',62,136,1165,46,21,INK,False,LEFT)
        text(p,'行驶方向  →',1198,130,229,48,24,TEAL,True,RIGHT)
        line(p,[(83,224),(1402,224)],MUTE,1.4,True);line(p,[(83,734),(1402,734)],MUTE,1.4,True)
        p.save();p.translate(698,479);p.scale(5,5)
        rect(p,-123,-7,258,14,'#000000')
        side_markers(p,0,0,name,True,'#000000')
        p.restore()
        for cy,sign in [(224,1),(734,-1)]:
            line(p,[(698,cy-12),(698,cy+sign*52)],TEAL,2.5)
            text(p,'轮轴',718,cy-19,77,38,18,TEAL,True)
        for point in (-72,2,82) if name=='H' else (2,82):
            x=698+5*point
            line(p,[(x,651),(x,679)],'#777777',1.5)
            text(p,'%+d'%point,x-49,677,98,43,20,MUTE,True)
        text(p,'沿两条虚线裁下。可用作定位纸，按黑区贴消光胶带。若直接使用纸张，先验证红外反射差异。',59,759,1360,60,20,MUTE,False,LEFT)
    p=header('R265 弧线   /   每片 45°')
    text(p,'中心线半径 265 mm，线宽 14 mm。按上下边缘描线，4 片接成一个半圆，两个端点要与直线相切。',64,133,1360,57,21,INK,False,LEFT)
    for direction,sy in ((-1,312),(1,755)):
        points=[]
        for rad,angles in ((R+7,range(-90,91)),(R-7,range(90,-91,-1))):
            for i in angles:
                a=math.radians(i/4)
                points.append((740+5*rad*math.sin(a),sy+direction*5*(rad*math.cos(a)-R)))
        poly(p,points,'#000000')
        for sign in (-1,1):
            line(p,[(740+5*rad*sign*math.sin(math.pi/8),sy+direction*5*(rad*math.cos(math.pi/8)-R)) for rad in [235,252]],MUTE,2)
    text(p,'外侧半径 272   ·   内侧半径 258',325,504,840,46,20,TEAL,True)
    p=header('车架定位    /    242 × 100')
    text(p,'车头向右。圆点为导柱参考位置，先比对实物孔距和干涉，再决定孔径与开孔。',70,126,1350,53,21,INK,False,LEFT)
    x,y=737.5,525
    rect(p,x-600,y-250,1210,500,None,0,BLACK,2)
    line(p,[(x-600,y),(x+610,y)],MUTE,1.5,True)
    for dx,caption in [(-92,'尾轮'),(0,'轮轴'),(78,'探头'),(99,'防倾支点')]:
        a=x+dx*5
        line(p,[(a,y-247),(a,y+246)],TEAL,1.5,True)
        text(p,caption,a-50,y-208,100,46,18,TEAL,True)
        text(p,'%+d'%dx,a-50,y+165,100,46,17,MUTE,True)
    for i in (-29,22):
        for j in (-39,39):
            cx=x+5*i;cy=y+5*j
            disc(p,cx,cy,15,None,INK,1.5);line(p,[(cx-20,cy),(cx+20,cy)],INK,1);line(p,[(cx,cy-20),(cx,cy+20)],INK,1)
    span(p,x-600,x+610,231,'242');vert(p,97,275,775,'100')
    text(p,'导柱中心相对轮轴中心    X = −29、+22    /    Y = ±39  mm。底座为结构外形参考，传感器与电机支架孔按实物配作。',68,793,1341,52,18,INK,False,LEFT)
    p=header('轻质货盘    /    194 × 101')
    text(p,'按外框制作，左右端各 15 mm 是托轨搭接区，避免加厚和凸出的螺钉。先用空货盘试装。',66,136,1330,54,22,INK,False,LEFT)
    rect(p,257.5,274,970,505,None,0,BLACK,2)
    for x in (332.5,1152.5):line(p,[(x,274),(x,779)],AMBER,2,True)
    rect(p,482.5,291.5,520,470,None,0,TEAL,2)
    line(p,[(742.5,276),(742.5,777)],MUTE,1,True);line(p,[(259,526.5),(1226,526.5)],MUTE,1,True)
    span(p,257.5,1227.5,228,'194');vert(p,201,274,779,'101')
    text(p,'中间框为 104 × 94 托板范围',492,399,503,58,21,TEAL,True)
    text(p,'车头 ↑',594,318,284,57,25,TEAL,True)
    text(p,'保持重心居中',530,569,430,50,20,MUTE)
    return book.finish()
