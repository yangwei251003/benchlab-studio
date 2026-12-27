"""Original, procedural art for the read-only observation room (1200 x 640)."""
from __future__ import annotations
from functools import lru_cache
from math import sin, cos, pi, exp
import random

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (QColor, QPainter, QPainterPath, QLinearGradient, QRadialGradient,
                           QPen, QBrush, QFont, QPolygonF, QPixmap)

from .team_store import NAMES, ROLES, ACTIVE

W,H=1200,640
STATIONS={"code":(215,255),"lead":(600,241),"qa":(985,255),
          "stress":(215,486),"rig":(600,475),"docs":(985,486)}
# shell, shaded shell, phosphor, icon
PALETTE={
    "lead":("#70f9da","#159988","#91ffe1","01"),
    "code":("#8bc3ff","#426dca","#72ddff","02"),
    "qa":("#ffc98c","#d56b36","#ffdd81","03"),
    "stress":("#ff99a5","#d24562","#ffadbf","04"),
    "docs":("#ceb4ff","#8155ba","#d6b4ff","05"),
    "rig":("#c4f095","#5f9e60","#c5ffa5","06"),
}
PHASE={"idle":"休息","connecting":"连接","working":"工作中","checking":"核验中","waiting":"等候",
       "repairing":"修订中","submitted":"待审","approved":"放行","accepted":"已交付",
       "completed":"完成","paused":"暂停","failed":"有异常","blocked":"待处理"}
INK="#142541"
CREAM="#ffefe1"

def brush(value):
    if isinstance(value,str):return QColor(value)
    return value


def gradient(y,h,*colors):
    g=QLinearGradient(0,y,0,y+h)
    for i,c in enumerate(colors):g.setColorAt(i/(len(colors)-1),brush(c))
    return g


def alpha(c,n):
    value=QColor(c)
    value.setAlpha(max(0,min(255,int(n))))
    return value


def pen(p,c,w=1):
    if c is None:p.setPen(Qt.NoPen)
    else:p.setPen(QPen(QBrush(brush(c)),w,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))


def box(p,x,y,w,h,r,c,b=None,l=1):
    pen(p,b,l);p.setBrush(brush(c))
    p.drawRoundedRect(QRectF(x,y,w,h),r,r)


def disk(p,x,y,w,h,c,b=None,l=1):
    pen(p,b,l);p.setBrush(brush(c))
    p.drawEllipse(QPointF(x,y),w,h)


def line(p,points,c,w=1.8):
    pen(p,c,w);p.setBrush(Qt.NoBrush)
    p.drawPolyline(QPolygonF([QPointF(*z) for z in points]))


def poly(p,pts,c,b=None,w=1):
    pen(p,b,w);p.setBrush(brush(c))
    p.drawPolygon(QPolygonF([QPointF(*a) for a in pts]))


def path(p,start,*curves,fill=None,stroke=None,w=1):
    s=QPainterPath(QPointF(*start))
    for row in curves:
        if len(row)==6:s.cubicTo(*row)
        elif len(row)==4:s.quadTo(*row)
        else:s.lineTo(*row)
    pen(p,stroke,w);p.setBrush(Qt.NoBrush if fill is None else brush(fill))
    p.drawPath(s)


def glow(p,x,y,r,c,a=135):
    g=QRadialGradient(x,y,r)
    g.setColorAt(0,alpha(c,a));g.setColorAt(.4,alpha(c,a*.46));g.setColorAt(1,alpha(c,0))
    disk(p,x,y,r,r,g)


@lru_cache(96)
def font(px,bold=True,mono=False):
    f=QFont("Consolas" if mono else "Microsoft YaHei UI")
    f.setPixelSize(px)
    f.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Medium)
    return f


def text(p,x,y,w,h,s,c=CREAM,px=15,bold=True,mono=False,align=Qt.AlignCenter):
    p.setFont(font(px,bold,mono))
    pen(p,c)
    p.drawText(QRectF(x,y,w,h),int(align),str(s))


def star(p,x,y,r,c):
    poly(p,[(x,y-r),(x+r*.2,y-r*.2),(x+r,y),(x+r*.2,y+r*.2),(x,y+r),(x-r*.2,y+r*.2),(x-r,y),(x-r*.2,y-r*.2)],c)


def plant(p,x,y,s=1):
    p.save();p.translate(x,y);p.scale(s,s)
    disk(p,3,0,30,7,"#38162942")
    for i,t in enumerate((-58,58,-28,35,0)):
        p.save();p.rotate(t)
        h=[32,35,44,39,55][i]
        line(p,[(0,-12),(0,-h)],"#265868",3)
        path(p,(0,-h+6),(-13,-h-7,-9,-h-18,1,-h-25),(9,-h-22,15,-h-3,0,-h+6),
             fill=gradient(-h-25,h,"#91e6ae","#3aab8c","#236e6e"),stroke="#21676a",w=1.5)
        line(p,[(0,-h+4),(0,-h-13)],"#297c76",1.5)
        p.restore()
    path(p,(-19,-25),(-16,-1),(0,6,16,-1),(19,-25),fill=gradient(-25,31,"#e6a784","#ac5353"),stroke=INK,w=2)
    box(p,-22,-31,44,11,4,"#ffce9b",INK,2)
    for a in range(-9,13,6):line(p,[(a,-16),(a,-10)],"#ffe5b7",2)
    p.restore()


def skyline(p,day):
    rng=random.Random(1201)
    sky=("#76c9ff","#ffd8b5","#ffe6b4") if day else ("#132652","#5a4a91","#ef92a7")
    box(p,0,0,W,219,0,gradient(0,173,*sky))
    disk(p,822,48,26,26,"#fff2bb" if day else "#fff4cc")
    glow(p,822,48,95,"#ffe9ae",128)
    if not day:
        disk(p,810,38,2,3,"#efdaae");disk(p,833,54,5,4,"#efdaae")
        for _ in range(86):
            x,y=rng.randint(70,1130),rng.randint(5,108)
            if _%10:disk(p,x,y,1,1,"#ffedc7")
            else:star(p,x,y,4,"#fff6bb")
    for x,y,s in ((312,50,1),(712,79,.85),(922,27,.55),(470,88,.55)):
        p.save();p.translate(x,y);p.scale(s,s)
        path(p,(-83,12),(-77,7,-49,3,-36,5),(-30,-6,-21,-13,-6,-8),(6,-34,46,-24,45,-3),
             (70,-1,64,7,90,10),(48,12,-21,15,-83,12),fill=alpha("#fff9e0" if day else "#c4a6ff",145 if day else 74))
        p.restore()
    for layer in range(2):
        x=0
        while x<W:
            w=rng.randrange(19,48);h=rng.randrange(23,102)-(layer*20)
            y=183-h
            color=(("#9badaf","#668f9a") if day else ("#605488","#343960"))[layer]
            box(p,x,y,w,h+6,1,color)
            if rng.random()<.28:
                box(p,x+w*.23,y-7,w*.54,8,2,color)
                line(p,[(x+w*.5,y-6),(x+w*.5,y-23)],color,1.5)
                disk(p,x+w*.5,y-24,1.5,1.5,"#fd8c8b")
            for row in range(5,h-6,9):
                for col in range(4,w-4,8):
                    if rng.random()<.45:
                        box(p,x+col,y+row,4,4,.8,alpha(rng.choice(("#ffee9e","#a3dcff","#ffc6ae")),60 if day else 155))
            x+=w+1
    # glazed wall and beams
    for x in (125,365,580,795,1035):
        poly(p,[(x+7,0),(x+42,0),(x-27,171),(x-61,171)],"#13ffffff")
        poly(p,[(x+49,0),(x+55,0),(x-15,171),(x-21,171)],"#16ffffff")
    for x in (92,356,491,707,862,1109):
        box(p,x-6,0,12,182,3,"#162841")
        box(p,x-5,0,3,180,1,"#475473")
    box(p,0,174,W,20,1,"#12283c")
    box(p,0,170,W,9,2,"#547089")
    box(p,0,170,W,3,1,"#a5b5b0")
    for x in (0,W-118):
        box(p,x,0,118,178,1,"#1b2d4c")
        for i in range(8):line(p,[(x+12+13*i,4),(x+12+13*i,164)],"#2b4362",2)
        for y in (58,118,170):
            box(p,x+6,y,106,6,2,"#ac7959",INK,1)
            box(p,x+6,y+6,106,4,1,"#4b3544")
        for a in range(9):
            h=rng.randrange(15,35)
            box(p,x+12+10*a,118-h,9,h,1,rng.choice(("#9bb5bf","#92d3a9","#df9c71","#db7759","#847fb8")))
            line(p,[(x+14+10*a,124-h),(x+18+10*a,124-h)],CREAM,1.5)
        plant(p,x+58,56,.65)
        box(p,x+26,133,64,36,6,"#486481",INK,2)
        box(p,x+34,139,48,16,4,INK)
        for y in (146,162):
            for i in range(4):disk(p,x+43+10*i,y,2,2,("#7affc8","#ffc676")[i%2])
    # Neon bench nameplate with a tiny trace symbol.
    box(p,481,14,238,52,14,"#17334e",INK,3)
    box(p,487,19,226,41,11,"#0d293d","#489186",1.5)
    glow(p,516,40,25,"#68ffd8",90)
    line(p,[(499,41),(505,41),(511,31),(518,49),(524,38),(532,38)],"#94ffe0",3)
    text(p,538,17,159,44,"BENCHLAB","#bdfbea",27,True,True)
    for x in (386,758):
        line(p,[(x,0),(x,39)],INK,4)
        glow(p,x,68,74,"#ffd177",140)
        box(p,x-9,32,18,16,4,"#e99758",INK,2)
        path(p,(x-28,60),(x-13,41),(x+13,41),(x+28,60),fill="#f7b659",stroke=INK,w=2.5)
        disk(p,x,61,28,6,"#ffebac",INK,1.8)
        disk(p,x,64,10,6,"#fffcd2")

def floor(p,day):
    box(p,0,188,W,H-188,0,gradient(188,460,*(
        ("#55667f","#608488","#486b77") if day else ("#263955","#34445e","#1e2c48"))))
    for x in range(-3,13):
        line(p,[(600+x*107,188),(600+x*160,H)],"#3019273c",2)
    for i in range(9):
        y=192+40*i+2*i*i
        line(p,[(0,y),(W,y)],"#471a243a",2)
        line(p,[(0,y+2),(W,y+2)],"#15b0d9df",1)
    for x in (216,985,600):
        glow(p,x,216,190,"#ffc077",88 if day else 45)
    for x in (18,1182):
        box(p,x-19,189,38,454,3,"#122642")
        box(p,x-6,197,12,433,5,"#496279")
        box(p,x-3,203,6,420,2,"#81d7c3")
        for y in (226,344,459,560):box(p,x-8,y,17,20,4,"#203555")
    for x in (408,792):
        line(p,[(x,188),(x,611)],"#141e35",10)
        line(p,[(x,188),(x,611)],"#42848c",2)
        for y in (200,365,515,606):
            disk(p,x,y,7,6,INK,"#6aadba",2)
    for y in (369,602):
        line(p,[(72,y),(1128,y)],INK,8)
        line(p,[(72,y),(1128,y)],"#529699",2)
        for x in (70,408,600,792,1130):
            disk(p,x,y,7,6,INK,"#699eaa",2)
            disk(p,x,y,2,2,"#7fefe2")
    for x,y,s in ((56,218,.8),(1148,222,.92),(62,390,.86),(1142,393,.91),(399,611,.56),(802,611,.6)):
        plant(p,x,y,s)
    for x in (116,291,875,1040):
        for i in range(4):
            line(p,[(x+12*i,610),(x+7+12*i,617)],"#648499",4)
    for x in (220,980):
        box(p,x-44,607,88,19,7,"#1c344b","#406479",1.3)
        for i in range(9):line(p,[(x-32+8*i,612),(x-34+8*i,621)],"#42617a",3)
    text(p,461,604,278,30,"C I R C U I T   ·   S T U D I O","#7393aa",14,True,True)


def surface(p,k):
    c,d,light,num=PALETTE[k]
    p.save();p.translate(*STATIONS[k])
    disk(p,0,75,156,35,"#39111a32")
    disk(p,0,77,139,25,"#690f1d31")
    box(p,-139,18,278,67,19,gradient(28,57,"#283857","#101c37"),"#101f35",3)
    for side in (-1,1):
        x=side*118
        box(p,x-12,36,24,48,8,"#445275",INK,2.5)
        box(p,x-7,56,14,12,3,d)
        box(p,x-12,79,24,6,2,"#17263f")
    # chair
    box(p,-62,-102,124,115,35,"#132740",INK,3)
    box(p,-55,-100,110,106,33,gradient(-100,110,"#627492","#22334e"),d,3)
    box(p,-30,-114,60,29,13,"#344866",INK,3)
    for i in range(2):
        y=7-10*i
        path(p,(-133,y-18),(-128,y-28,-125,y-32,-112,y-32),(113,y-32),
             (126,y-32,129,y-30,134,y-17),(151,y+18),(158,y+36,143,y+44,132,y+44),
             (-132,y+44),(-147,y+44,-157,y+38,-151,y+18),(-133,y-18),
             fill=gradient(y-28,74,*(
                 ("#af7055","#774655") if not i else ("#f0bb84","#d78d63"))),stroke=INK,w=3)
    line(p,[(-144,34),(-136,38),(133,38),(143,34)],"#ffcf95",3.2)
    path(p,(-91,-14),(86,-14),(104,29),(-103,29),(-91,-14),fill="#264864",stroke="#ffe1a2",w=1.2)
    for x in range(-80,84,20):line(p,[(x*.9,-13),(x,28)],"#495e74",.9)
    for i in range(4):line(p,[(-89-2*i,-5+9*i),(89+2*i,-5+9*i)],"#495e74",.9)
    # status marquee receives the live LED and phase later
    box(p,-113,47,226,41,13,"#0b2036","#263e58",2.3)
    box(p,-108,51,216,33,10,"#1e364d")
    box(p,-108,51,41,33,10,d)
    text(p,-107,51,39,32,num,"#ffffff",18,True,True)
    text(p,-65,51,101,32,ROLES[k].replace("固件工程师","固件开发"),"#e4f7fa",16)
    p.restore()


def room(p,day):
    skyline(p,day)
    floor(p,day)
    for k in STATIONS:surface(p,k)


def starface(p,x,y,r,c):
    pts=[(x+r*(1 if i%2==0 else .53)*sin(i*pi/5),y-r*(1 if i%2==0 else .53)*cos(i*pi/5)) for i in range(10)]
    poly(p,pts,c)


def head(p,k,t,moving,pulse,look,glad,concern,fixed=False):
    c,d,light,num=PALETTE[k]
    offset=int(num)
    nod=(sin(t*5.2+offset)*2.1 if moving else sin(t*2+offset)*1.25)
    p.save()
    if not fixed:
        p.translate(look*2,-74+nod-pulse*5)
        p.rotate((sin(t*2+offset)*2 if moving else cos(t*1.8+offset)*1.2)+look*3-pulse*7)
    if k in ("code","rig","lead"):
        tx=3*cos(t*2+offset)
        line(p,[(0,-30),(tx,-51)],INK,5)
        if k=="rig":
            for side in (-1,1):
                path(p,(tx,-45),(tx+2*side,-67,tx+22*side,-64),(tx+19*side,-48,tx,-45),
                     fill="#a6ed96",stroke="#246478",w=2.5)
        else:
            glow(p,tx,-54,19,c,143+75*sin(t*4))
            disk(p,tx,-54,7,7,c,INK,2.4)
            disk(p,tx-2,-56,2,2,CREAM)
    if k=="docs":
        for side in (-1,1):
            p.save();p.translate(24*side,-24);p.rotate(22*side+sin(t*2)*4)
            box(p,-9,-39,18,49,8,gradient(-38,47,"#faedff",c),INK,3)
            box(p,-4,-32,8,28,4,"#f9a9c7");p.restore()
    if k=="qa":
        for side in (-1,1):
            poly(p,[(side*9,-29),(side*37,-49),(side*44,-14)],c,INK,3)
            poly(p,[(side*19,-31),(side*34,-42),(side*37,-24)],"#e38077")
    for side in (-1,1):
        box(p,side*46-11,-15,22,32,9,gradient(-15,32,c,d),INK,3)
        box(p,side*50-4,-7,8,16,4,light)
    box(p,-48,-36,96,74,30,gradient(-35,79,"#fff8ed","#f6eee4","#abbcd4"),INK,3.4)
    box(p,-43,-33,86,56,23,gradient(-33,56,"#ffffff","#d8e6eb"))
    box(p,-40,-24,80,54,23,d)
    box(p,-40,-26,80,52,22,gradient(-25,54,"#182440","#123545","#1e4758"),INK,2.4)
    path(p,(-35,-7),(-30,-24,-20,-21,-6,-21),(11,-21),(-15,-14,-35,-5),fill="#33c7faff")
    blink=(t*.24+.143*offset)%1>.963
    for side in (-1,1):
        x=look*4+side*15
        glow(p,x,-2,14,light,68)
        if blink or glad or (pulse>.35 and side==-1):
            path(p,(x-6,1),(x,-9 if not blink else 4,x+6,1),stroke=light,w=4)
        elif concern:
            line(p,[(x-5,-7+side*2),(x+4,-7-side*2)],light,2.8)
            disk(p,x,-1,3.7,4.9,light)
        else:
            box(p,x-4,-10,8,16,4,light)
            disk(p,x-1,-7,2,2,"#f6fffe")
        disk(p,24*side,10,5,2.6,"#b4ff9c9c")
    path(p,(-5+look*4,9),(look*4,4 if concern else 16,5+look*4,9),stroke=light,w=2.5)
    if k=="lead":
        for side in (-1,1):
            box(p,side*17-15,-16,30,27,11,alpha(c,26),"#fce6a5",2.4)
        line(p,[(-3,-6),(3,-6)],"#fce6a5",2)
        path(p,(49,4),(53,16,42,20,31,20),stroke=INK,w=3)
        box(p,25,15,12,9,4,c,INK,1)
    elif k=="stress":
        path(p,(-46,-23),(-45,-63,40,-62,46,-23),fill=gradient(-54,35,c,d),stroke=INK,w=3)
        box(p,-51,-31,102,12,6,c,INK,2.4)
        box(p,-9,-54,18,30,6,"#ffba87",INK,2.1)
        box(p,-4,-50,8,16,4,"#ffe7ae")
    elif k=="code":
        path(p,(-46,-21),(-54,-60,53,-60,46,-20),stroke=INK,w=7)
        path(p,(-46,-21),(-54,-60,53,-60,46,-20),stroke=c,w=3)
        for side in (-1,1):
            box(p,side*49-9,-17,18,37,8,d,INK,2.5)
            line(p,[(side*50,-8),(side*50,11)],light,3)
    elif k=="docs":
        starface(p,32,-25,11,"#ffc45f")
    p.restore()

def screen(p,x,y,w,h,k,t,busy):
    c,d,light,num=PALETTE[k]
    disk(p,x+w*.5,y+h+8,w*.32,4,"#21344a")
    box(p,x+w*.5-7,y+h-2,14,10,2,"#57718c",INK,2)
    box(p,x,y,w,h,6,"#394e67",INK,2.4)
    box(p,x+4,y+4,w-8,h-9,4,gradient(y,h,"#0c223b","#104657"))
    if busy:glow(p,x+w/2,y+h/2,w*.68,c,48)
    if k in ("code","docs"):
        for i in range(5):
            width=(i*19+11)%(int(w)-31)+11
            if busy and i==4:width*=.2+.8*(t%1)
            a=x+9+(5 if i in (1,2,4) else 0)
            b=y+10+i*6
            line(p,[(a,b),(a+width,b)],("#cfb9ff","#95ffe2","#edaeff","#ffcf83","#80dbff")[i],2.6)
    elif k=="stress" or k=="rig":
        for i in range(4):line(p,[(x+8,y+10+7*i),(x+w-8,y+10+7*i)],"#496077",.8)
        samples=[]
        for i in range(int(w)-16):
            v=((i/(w-16))+t*.4)%1 if busy else i/(w-16)
            a=1 if .29<v<.58 else .3 if .69<v<.83 else 0
            samples.append((x+8+i,y+h*.73-a*h*.44))
        line(p,samples,light,2)
    elif k=="qa":
        for i in range(3):
            y0=y+11+i*10
            line(p,[(x+20,y0),(x+w-10,y0)],"#517389",2.8)
            if not busy or (t%1.8)*2>=i:
                line(p,[(x+9,y0),(x+12,y0+2),(x+16,y0-3)],light,2.2)
    else:
        for i in range(3):
            a,b=x+10+i*14,y+12+9*(i%2)
            if i:line(p,[(a-14,b+(9 if i%2==0 else -9)),(a,b)],"#64babe",2.3)
            disk(p,a,b,4,4,light if i!=1 else "#ffcb7f")
    disk(p,x+w-9,y+h-3,1.5,1.5,light)


def instruments(p,k,t,busy,phase):
    c,d,light,num=PALETTE[k]
    accent=light if busy else "#86a6ba"
    # Equipment is drawn on the back half of a laminated desk.
    p.save();p.translate(-104,-9);p.rotate(-6)
    if k=="docs":
        for i in range(3):
            box(p,-28+i*2,-8-i*4,48,29,4,("#bc759f","#efa870","#80b8ac")[i],INK,2)
            box(p,-25+i*2,-2-i*4,42,5,2,"#ffeed2")
        box(p,-23,-43,45,27,4,"#ffefd7",INK,2)
        box(p,-9,-46,17,6,2,"#ec995d")
        for i in range(3):line(p,[(-17,i*6-36),(10,i*6-36)],"#b59e89",2)
    elif k=="stress":
        box(p,-29,-30,56,48,6,gradient(-30,48,"#a6c1d2","#596b85"),INK,2.2)
        disk(p,-1,-10,18,17,"#152944",INK,2)
        for i in range(7):
            a=(i-3)*.55
            line(p,[(-1+11*sin(a),-10-11*cos(a)),(-1+15*sin(a),-10-15*cos(a))],
                 "#ff8095" if i>4 else "#a9e8d1",2)
        a=(sin(t*4)*1.28+.34) if busy else -.95
        line(p,[(-1,-9),(-1+13*sin(a),-10-13*cos(a))],"#ff946d",2.5)
        disk(p,-1,-9,3,3,"#fdf7d3")
        for i in range(4):disk(p,-17+i*11,11,3,3,c if busy and int(t*6)%4==i else "#3d4f6b")
    else:screen(p,-33,-41,67,48,k,t,busy)
    p.restore()
    if k=="docs":
        box(p,77,-25,58,44,8,"#c2d1e0",INK,2)
        box(p,83,-7,46,13,4,"#233b56")
        l=18+(t*.85)%1*17 if busy else 25
        box(p,87,-l,38,l,2,"#ffead1",INK,1.7)
        for i in range(4):
            if l>=10+i*5:line(p,[(93,6-l+i*5),(116,6-l+i*5)],"#b98d83",2)
        disk(p,126,11,3,3,accent)
    elif k=="qa":
        box(p,79,7,53,13,4,"#698da1",INK,2)
        path(p,(106,9),(142,-2,119,-36,103,-35),stroke=INK,w=14)
        path(p,(106,9),(142,-2,119,-36,103,-35),stroke="#9fb6c6",w=8)
        p.save();p.translate(95,-28);p.rotate(-28)
        box(p,-7,-21,14,45,3,"#e4e1d4",INK,2);box(p,-10,-26,20,8,3,INK);box(p,-5,18,10,7,2,INK);p.restore()
        line(p,[(82,1),(110,1)],"#193451",6)
        disk(p,106,11,5,5,"#fdd881",INK,1.5)
        if busy:glow(p,94,-4,17,light,120)
    elif k=="lead":
        plant(p,108,16,.59)
    else:
        p.save();p.translate(103,2);p.rotate(6)
        if k=="code":
            disk(p,-9,12,15,6,"#23495f")
            box(p,-22,-23,26,35,4,"#edb367",INK,2)
            disk(p,-9,-23,14,6,"#ffe0ac",INK,1.6)
            disk(p,-9,-23,10,3,"#693f3c")
            path(p,(3,-15),(23,-19,22,3,4,2),stroke="#ffca8a",w=4)
            a=(t*.6)%1
            for i in range(2):
                h=(a+i*.4)%1
                path(p,(-11,-29-16*h),(-18,-34-16*h,-2,-35-16*h,-9,-40-16*h),stroke=alpha("#f9f6ef",160*(1-h)),w=2)
        elif k=="rig":
            box(p,-23,-31,51,48,7,"#32455b",INK,2.4)
            for i in range(3):
                box(p,-18,-25+12*i,40,9,3,"#141e34")
                for n in range(4):disk(p,-12+9*n,-21+i*12,2.1,2.1,light if (i+n+int(t*5)*int(busy))%3 else "#417368")
        else:screen(p,-26,-42,57,48,k,t,busy)
        p.restore()
    if k=="code":
        box(p,-44,-8,88,32,6,"#526986",INK,2)
        for j in range(3):
            for i in range(9):
                box(p,-39+i*9,-4+j*8,7,5,1.5,accent if busy and int(t*9)%9==i else "#22354e")
        box(p,-22,14,44,5,2,"#93b6ce")
    elif k=="lead":
        p.save();p.rotate(5)
        box(p,-50,-14,100,43,6,"#7497a9",INK,3)
        box(p,-45,-10,90,34,4,"#0e3947")
        for l in (1,-1):
            box(p,l*31-5,-3,11,13,1,"#438982")
            line(p,[(l*25,3),(l*15,3),(l*9,12),(0,12)],"#92ead6",1.4)
        box(p,-8,-5,16,16,3,"#f0cf85")
        if busy:line(p,[(-43+85*(t%1),-8),(-43+85*(t%1),19)],light,1.8)
        p.restore()
    elif k=="docs":
        p.save();p.rotate(-5)
        box(p,-39,-9,78,37,3,"#ffefce",INK,1.6)
        line(p,[(0,-8),(0,27)],"#b59679",1.7)
        for j in range(5):
            line(p,[(-33,-3+j*6),(-6,-3+j*6)],"#ac967d",1.5)
            if not busy or j<t%2*3:line(p,[(6,-3+j*6),(32,-3+j*6)],"#9578a7",1.5)
        p.restore()
    else:
        box(p,-46,-10,92,35,4,"#2f806e",INK,2.1)
        for dx in (-36,36):
            for dy in (-3,18):
                disk(p,dx,dy,2.2,2.2,"#fbd486")
                line(p,[(dx,dy),(dx*.6,dy),(dx*.44,7)],"#81c880",1.4)
        box(p,-12,-3,24,21,4,INK,"#94c899",1)
        for i in range(5):
            for y in (-5,20):box(p,-10+4.5*i,y,2.5,4,1,"#ffc581")
        if k=="rig":
            for i in range(4):disk(p,23,0+i*5,2,2,"#c8fcab" if busy and int(t*6)%4==i else "#46584b")
        elif k=="stress":
            disk(p,13,10,15,10,INK);disk(p,13,6+sin(t*8)*int(busy)*2,12,9,"#f66165",INK,1.5)

class Pieces:
    """Cache each head and instrument separately. Movement and hands remain continuous."""
    def __init__(self):
        self.sprites={}
        self.scale=1.5
    def sprite(self,p,key,x,y,w,h,paint):
        if key not in self.sprites:
            pix=QPixmap(int(w*self.scale),int(h*self.scale))
            pix.fill(Qt.transparent)
            q=QPainter(pix)
            try:
                q.setRenderHint(QPainter.Antialiasing)
                q.scale(self.scale,self.scale);q.translate(-x,-y)
                paint(q)
            finally:q.end()
            if len(self.sprites)>120:self.sprites.pop(next(iter(self.sprites)))
            self.sprites[key]=pix
        surf=self.sprites[key]
        p.drawPixmap(QRectF(x,y,w,h),surf,QRectF(surf.rect()))
    def draw(self,p,k,t,busy,pulse,look,glad,danger,phase):
        offset=int(PALETTE[k][3])
        blink=(t*.24+.143*offset)%1>.963
        if pulse or abs(look)>.4:
            head(p,k,t,busy,pulse,look,glad,danger)
        else:
            p.save()
            p.translate(look*2,-74+(sin(t*5.2+offset)*2.1 if busy else sin(t*2+offset)*1.25))
            p.rotate((sin(t*2+offset)*2 if busy else cos(t*1.8+offset)*1.2)+look*3)
            self.sprite(p,(k,"head",blink,glad,danger),-64,-78,128,124,
                        lambda q:head(q,k,t,busy,0,0,glad,danger,True))
            p.restore()
        cycle=int(t*8)%12 if busy or k=="code" else 0
        self.sprite(p,(k,"gear",busy,cycle),-150,-85,300,122,
                    lambda q:instruments(q,k,cycle/8,busy,phase))


def person(p,k,t,phase,pulse=0,focus=False,look=0,pieces=None):
    """Idle, typing, testing and acknowledgement poses share a stable desk contact."""
    p.save();p.translate(*STATIONS[k])
    c,d,light,num=PALETTE[k]
    busy=phase in ACTIVE
    danger=phase in ("failed","blocked","repairing")
    ok=phase in ("completed","accepted")
    wave=t*(8 if k in ("code","docs","stress") else 5)+int(num)*2
    if busy or focus:glow(p,0,-58,123,light,70 if not focus else 128)
    if focus:
        for side in (-1,1):
            for v in (0,1):
                x0=side*(163+2*sin(t*4));y0=(98 if v else -142)
                line(p,[(x0,y0+(1-2*v)*22),(x0,y0),(x0-25*side,y0)],light,3.3)
    # insulated body and collar
    box(p,-33,-46,66,52,16,gradient(-45,52,c,d),INK,3)
    box(p,-17,-31,34,14,5,"#243854",INK,2)
    box(p,-12,-26,24,5,2,accent_for(phase,light))
    if pieces:pieces.draw(p,k,t,busy,pulse,look,ok and (t%6<1),danger,phase)
    else:
        head(p,k,t,busy,pulse,look,ok and (t%6<1),danger)
        instruments(p,k,t,busy,phase)
    for side in (-1,1):
        x=side*37;y=7
        if busy:
            x+=4*sin(wave*.7+side)
            y+=4*sin(wave+side*1.6)
        if k=="stress" and side==1:x=15
        if k=="docs" and side==1:x=34;y-=5
        if k=="qa" and side==1:x=46;y-=12
        if pulse and side==1:x+=26*pulse;y-=80*pulse
        for tint,thick in ((INK,16),(d,11)):
            path(p,(side*28,-32),(side*57,-18,side*55,2,x,y),stroke=tint,w=thick)
        if k=="docs" and side==1:
            ax=x-15;ay=y+11
            line(p,[(ax,ay),(ax+19,ay-19)],INK,6)
            line(p,[(ax+2,ay-2),(ax+19,ay-19)],"#ffae54",3.3)
        if k=="qa" and side==1:
            line(p,[(x-29,y-14),(x+3,y+6)],INK,6)
            disk(p,x-30,y-17,14,14,"#9561a7c7",INK,4)
            disk(p,x-34,y-21,4,4,"#aaffffff")
        disk(p,x,y,11,9,gradient(y-9,17,"#fff7ec","#a4b9cd"),INK,2.5)
    if busy and k in ("stress","rig"):
        for i in range(4):
            a=(t*1.45+.25*i)%1
            x=12+sin(1.7*i)*35*a;y=-4-30*a
            star(p,x,y,6*(1-a),light)
    status=accent_for(phase,light)
    if busy:
        glow(p,45,67,12,status,110+80*sin(t*5))
    disk(p,45,67,4,4,status)
    text(p,51,50,56,33,PHASE.get(phase,"休息"),status,14)
    # Only physical labels and effects. This layer has no reference to the director.
    if pulse>0:
        for i in range(5):
            a=pi*(i/4)
            star(p,cos(a)*(95-37*pulse),-66-sin(a)*(95-35*pulse),3+6*pulse,"#ffe798")
    elif phase in ("submitted","repairing","failed","blocked","accepted","completed"):
        x=76;y=-93+2*sin(t*3+int(num))
        box(p,x-17,y-14,34,28,10,INK,status,2)
        if ok:line(p,[(x-8,y),(x-2,y+5),(x+7,y-6)],status,3)
        elif phase=="submitted":
            box(p,x-10,y-7,20,14,3,INK,status,1.6)
            line(p,[(x-9,y-5),(x,y+1),(x+9,y-5)],status,1.7)
        else:text(p,x-11,y-15,22,29,"!",status,21,True,True)
    p.restore()


def accent_for(phase,color):
    if phase in ("accepted","completed"):return "#80f7c9"
    if phase in ("failed","blocked","repairing"):return "#ff9f82"
    if phase in ("submitted","paused","waiting"):return "#ffd282"
    if phase=="idle":return "#a4bdce"
    return color


def flight(p,k,to,fraction,returned):
    if k==to or to not in STATIONS or k not in STATIONS:return
    a,b=STATIONS[k];u,v=STATIONS[to]
    c="#ffaa89" if returned else PALETTE[k][2]
    def at(t):
        return (a+(u-a)*t+sin(t*pi)*(56 if a==u else 0),b-57+(v-b)*t-75*sin(pi*t))
    q=fraction*fraction*(3-2*fraction)
    for j in range(11):
        r=q-.014*(11-j)
        if r<0:continue
        x,y=at(r)
        disk(p,x,y,1.3+j*.24,1.3+j*.24,alpha(c,30+j*13))
    x,y=at(q);glow(p,x,y,34,c,175)
    p.save();p.translate(x,y);p.rotate((q-.5)*27)
    box(p,-14,-10,28,20,4,c,INK,2.3)
    line(p,[(-13,-7),(0,2),(13,-7)],INK,2)
    p.restore()
