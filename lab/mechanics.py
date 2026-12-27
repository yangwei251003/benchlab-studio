"""Dimensioned diagrams share the exact geometry used by the software-in-loop test."""
from .canvas import *
from .agv import STOPS,TABS,TAB_WIDTH,TAB_REACH,MARK,BAR,TRACK,X0,X1,YT,YB,YC,R,xy_at
from PySide6.QtGui import QPageLayout,QPageSize,QPdfWriter
from PySide6.QtCore import QMarginsF
from math import sin,cos,pi
OFFSET_X=130;OFFSET_Y=85
def span(p,a,b,y,lab,c=TEAL,ext=10,size=20):
    line(p,[(a,y-ext),(a,y+ext)],c,1.8);line(p,[(b,y-ext),(b,y+ext)],c,1.8)
    line(p,[(a,y),(b,y)],c,1.5)
    for x,d in ((a,1),(b,-1)):poly(p,[(x,y),(x+d*8,y-4),(x+d*8,y+4)],c)
    w=min(max(34,len(lab)*size*.64),b-a-16)
    rect(p,(a+b-w)/2,y-15,w,30,WHITE,4)
    text(p,lab,(a+b-w)/2,y-15,w,30,size,c,True)
def vert(p,x,y,t,lab,c=TEAL,size=18):
    p.save();p.translate(x,t);p.rotate(-90);span(p,0,t-y,0,lab,c,size=size);p.restore()
def sub(p,x,y,num,name):
    disc(p,x+14,y+16,14,TEAL);text(p,num,x+1,y+1,26,28,18,WHITE,True,mono=True)
    text(p,name,x+40,y-2,445,35,22,INK,True,LEFT)
def side_markers(p,cx,cy,station,back=False,c=BLACK):
    sign=-1 if station=='B' and not back else 1
    rect(p,cx+sign*MARK-BAR/2,cy-32,BAR,64,c)
    for offset,side in TABS[station]:
        rect(p,cx+sign*(MARK+offset)-TAB_WIDTH/2,cy+min(0,TAB_REACH*sign*side),TAB_WIDTH,TAB_REACH,c)
def track(p):
    rect(p,0,0,1240,784,WHITE)
    sub(p,20,13,'1','轨道放样   ·   单位 mm')
    text(p,'平整白底，消光黑线。坐标从场地左上角量起。',602,8,611,42,19,MUTE,False,RIGHT)
    x=32;y=98;scale=.615
    span(p,x,x+1900*scale,69,'1900');vert(p,x+1900*scale+16,y,y+1100*scale,'1100')
    p.save();p.translate(x,y);p.scale(scale,scale)
    rect(p,0,0,1900,1100,'#f3f8f6',8,'#bbd3ca',2)
    p.translate(OFFSET_X,OFFSET_Y)
    line(p,[(X0,YT-108),(X0,YB+102)],'#a9c6bd',3,True)
    line(p,[(X1,YT-108),(X1,YB+102)],'#a9c6bd',3,True)
    for xx in (X0,X1):
        disc(p,xx,YC,7,TEAL)
        text(p,'圆心 (%d, 550)'%(xx+OFFSET_X),xx-160,YC+18,320,49,26,MUTE,True)
    span(p,X0,X1,YC-42,'1000',size=28)
    line(p,[(X1,YC),(X1+R,YC)],TEAL,2,True)
    text(p,'R265',X1+14,YC-59,210,57,30,TEAL,True)
    rect(p,X0-R,YT,X1-X0+2*R,2*R,None,R,BLACK,TRACK)
    for station,d in STOPS.items():
        cx,cy,_=xy_at(d);back=station=='B'
        if station!='H':
            for s in (-1,1):
                rect(p,cx-75,cy+91*s-9,150,18,'#ce9146',4)
        else:rect(p,cx-121,cy-70,242,140,None,9,TEAL,3)
        side_markers(p,cx,cy,station)
        disc(p,cx,cy,6,'#f0a11b',WHITE,2)
        xx=cx-232;yy=cy+139 if back else cy-248
        rect(p,xx,yy,464,105,WHITE,18,'#c7ded5',2)
        text(p,station+'  '+{'A':'取货 · 左标','B':'卸货 · 右标','H':'起点 · 先左后右'}[station],xx,yy+5,464,54,31,TEAL,True)
        text(p,'轴心  (%d, %d)'%(round(cx+OFFSET_X),round(cy+OFFSET_Y)),xx,yy+56,464,42,26,MUTE,True)
        text(p,'横标 X '+str(round(cx+OFFSET_X+(-MARK if back else MARK))),xx,cy-153 if back else cy+104,466,40,24,MUTE)
    for px,py,sgn in [(800,YT,1),(412,YB,-1),(1146,YB,-1)]:
        poly(p,[(px+26*sgn,py),(px-23*sgn,py-24),(px-23*sgn,py+24)],TEAL)
    text(p,'顺时针    H  →  A  →  B  →  H',360,YC+3,913,82,32,TEAL,True)
    text(p,'导向线宽 14',1095,878,407,40,25,MUTE,True)
    text(p,'横标中心前移 82',1095,921,407,40,25,MUTE,True)
    p.restore()
def stations(p):
    rect(p,0,0,1240,784,WHITE)
    sub(p,20,12,'2','识别标贴法   ·   每站都按车头向右看')
    text(p,'短标宽 32，中心线到侧边 30。停车横标 28 × 64。',624,11,589,39,18,MUTE,False,RIGHT)
    for j,(name,lab) in enumerate([('A','左标'),('B','右标'),('H','先左后右')]):
        x=21+403*j
        rect(p,x,65,389,290,ICE,16,BORDER,2)
        text(p,name+'     /     '+lab,x+12,75,360,44,24,TEAL,True)
        p.save();p.translate(x+185,211);p.scale(1.47,1.47)
        rect(p,-122,-7,247,14,BLACK);side_markers(p,0,0,name,True)
        line(p,[(0,-50),(0,50)],'#e19416',1.6,True)
        disc(p,0,0,3.5,AMBER,WHITE)
        poly(p,[(128,0),(113,-13),(113,13)],TEAL)
        p.restore()
        text(p,('短标中心  +2' if j<2 else '短标中心  −72、+2')+'    /    横标  +82',x+4,291,381,42,19,INK,True)
    sub(p,20,392,'3','车头与循迹板定位')
    text(p,'轴心在 0，探头中心线在 +78。全黑横标必须覆盖五路。',577,389,625,38,18,MUTE,False,RIGHT)
    p.save();p.translate(345,592);p.scale(2.05,2.05)
    rect(p,-144,-7,288,14,'#c3d6d0')
    rect(p,-120,-50,242,100,'#e3f2ee',6,'#326a61',1.3)
    for s in (-1,1):rect(p,-20,61*s-8,40,16,INK,4)
    line(p,[(0,-70),(0,70)],TEAL,1,True)
    rect(p,68,-18.5,20,37,INK,1)
    for t in range(5):disc(p,78,(t-2)*8,2.65,'#f6c360')
    poly(p,[(148,0),(130,-10),(130,10)],TEAL)
    p.restore()
    span(p,345,345+78*2.05,446,'78')
    vert(p,88,592-61*2.05,592+61*2.05,'122')
    text(p,'向前',584,549,93,33,18,TEAL,True)
    for j,t in enumerate(['1    从车上朝前看，PA0 最左，PA4 最右。','2    白底读数低，黑胶带高。逐路录下原始值。','3    从 5 mm 高度试起，板面与地面平行。','4    先手推检查左右码，再架空验证轮向。','5    开始时空车置于 H，保持平台在下限。']):
        text(p,t,689,470+52*j,525,48,20,INK,False,LEFT)
    text(p,'若车停得早或晚，按实测停车误差整体微移该站全部标记，保持相对间距。',22,734,1190,39,19,AMBER,True)
def lift(p):
    rect(p,0,0,1240,784,WHITE)
    sub(p,19,12,'4','穿越式货架   ·   车头方向剖视')
    text(p,'尺寸为样机设计值，实际开孔与行程按到货件试装。',547,6,654,47,18,MUTE,False,RIGHT)
    for j in range(2):
        x=312+j*612
        rect(p,x-293,62,588,394,ICE,18,BORDER,2)
        text(p,['低位进入   ·   平台 94','高位通过   ·   平台 106'][j],x-261,66,522,50,23,INK,True)
        p.save();p.translate(x,408);p.scale(2.22,2.22)
        rect(p,-122,-1,244,2,'#9dbab4')
        for s in (-1,1):
            rect(p,s*101-3,-100,6,100,'#ac7950',1)
            rect(p,82 if s>0 else -104,-100,22,6,'#935d32',1)
            rect(p,61*s-8,-40,16,40,INK,3)
            rect(p,s*39-3,-82,6,50,'#6d8285',1)
        rect(p,-50,-33,100,4,INK,1)
        y=94+12*j;z=100+6*j
        rect(p,-97,-z-4,194,4,'#36484f',1)
        rect(p,-52,-y,104,6,'#f6b72c',1)
        for s in (-1,1):rect(p,s*39-5,-y+6,10,24,'#ca9347',2)
        rect(p,-15,-63,30,30,INK,2)
        rect(p,-8,-y+6,16,y-68,'#83a4a2',1)
        disc(p,0,-59,5,WHITE)
        p.restore()
        span(p,x-97*2.22,x+97*2.22,139,'194  货盘')
        span(p,x-82*2.22,x+82*2.22,358,'164  净宽')
        vert(p,x-254,186,408,'100')
        text(p,'下方净空约 6' if not j else '货盘离轨约 6',x-200,411,400,36,18,TEAL,True)
    sub(p,21,478,'5','升降连杆与开关')
    rect(p,34,535,415,212,'#f2f7f5',13)
    for z,shade in [(577,TEAL),(685,AMBER)]:
        rect(p,170,z-15,194,30,None,10,shade,4)
        line(p,[(99,632),(200,z)],shade,9);disc(p,200,z,9,shade,WHITE,2)
    disc(p,99,632,27,INK);disc(p,99,632,10,WHITE)
    vert(p,394,577,685,'12')
    text(p,'曲柄半径约 13  /  销在横槽内滑动',49,705,381,35,18,MUTE)
    for j,t in enumerate(['门架两托轨同高，顶面离地 100，轨长约 150。','托板宽 104，货盘初样 101 × 194 × 4。保持重心居中。','上下限分别在 94 / 106 触发，保留机械余量。','空载校中位，再从小行程逐步调节。载物开关只测有无。','先手推全程。运动时手离开导柱、舵臂和轮胎。']):
        text(p,t,493,526+47*j,722,44,20,INK,False,LEFT)
class Mechanics(BoardCanvas):
    def __init__(self):
        super().__init__();self.cw,self.ch=1240,784;self.which=0;self.bg=WHITE
    def scene(self,p):[track,stations,lift][self.which](p)
    def select(self,n):self.which=n;self.fit()
