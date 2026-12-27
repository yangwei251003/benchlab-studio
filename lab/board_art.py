"""Original, scalable board silhouettes. For visual identification, not a drilling guide."""
from __future__ import annotations

from .canvas import rect, line, disc, text, poly


def board_art(p,b,x,y,w,h):
    p.save()
    scale=min(w/240,h/124)
    p.translate(x+(w-240*scale)/2,y+(h-124*scale)/2)
    p.scale(scale,scale)
    ink="#163641"
    gold="#edbe68"
    mask={"uno":"#087ca1","mega":"#086795","pico":"#108160","f103":"#22548f","c3":"#253642"}[b.key]
    avr=b.backend=="avr"
    width=184 if b.key=="uno" else 220
    height=114 if avr else 88
    u=(240-width)/2+5
    v=(124-height)/2
    rect(p,u+1,v+5,width,height,"#163e4532",8)
    if avr:
        def body(d,colour):
            poly(p,[(u,v+d),(u+width-23,v+d),(u+width-16,v+d+7),(u+width-5,v+d+7),
                    (u+width,v+d+13),(u+width,v+d+height-10),(u+width-11,v+d+height),
                    (u,v+d+height)],colour)
        body(3,ink);body(0,mask)
    else:
        rect(p,u,v+3,width,height,ink,7)
        rect(p,u,v,width,height,mask,7)
    def header(a,c,n):
        rect(p,a-4.5,c-5,n*8.2+1,10,"#1a2933",1)
        for j in range(n):
            xx=a+j*8.2
            rect(p,xx-2.6,c-2.6,5.2,5.2,"#3d525d",.4)
            rect(p,xx-1.6,c-1.7,3.2,3.2,"#0b1824",.4)
    # Traces and small passives under the package.
    for j in range(7):
        line(p,[(119+j*4,61),(119+j*4,35+j*2),(99+j*5,17+j*1.2)],"#78d9c862",1.35)
        line(p,[(124+j*4,72),(124+j*4,81+j*1.6),(111+j*3,95+j)],"#78d9c865",1.25)
    if avr:
        for sy in (v+11,v+height-11):
            header(u+39,sy,8)
            header(u+115,sy,7 if b.key=="uno" else 9)
        for sy in (v+8,v+height-8):
            for sx in (u+9,u+width-23):
                disc(p,sx,sy,4,"#e2eced","#a2e6d9",1.5)
        if b.key=="mega":
            for xx in (u+width-18,u+width-9):
                for j in range(9):
                    rect(p,xx-4,v+19+8.1*j,8,8,ink)
                    disc(p,xx,v+23+8.1*j,1.6,"#849396")
        rect(p,u-7,v+72,37,25,"#141d26",3)
        rect(p,u-8,v+72,8,25,"#323c45",1)
        for sx in (u+45,u+58):
            disc(p,sx,v+83,6,ink)
            disc(p,sx,v+82,5,"#c4dadd")
            line(p,[(sx-3,v+82),(sx+3,v+82)],"#809596",1)
    else:
        count=15 if b.key=="c3" else 20
        for j in range(count):
            for sy in (v+7,v+height-7):
                sx=u+9+j*(width-18)/(count-1)
                rect(p,sx-3.4,sy-5,6.8,10,gold if b.legacy else "#d7d9c3",2)
                disc(p,sx,sy,2,ink)
        if b.legacy:
            for j in range(4):
                rect(p,u+width-10,44+11*j,19,4,gold,.6)
            rect(p,u+width-14,42,9,41,ink,1)
    yy=v+32 if avr else v+height/2-11
    rect(p,u-11,yy,33,22,"#dce4e5",3,"#a7b5bd")
    rect(p,u-11,yy+2,7,18,"#697d88",1)
    for j in range(2):
        rect(p,u+4,yy+5+j*9,6,3,"#627581",1)
    # The UNO illustration uses a through-hole package, the others a square IC.
    if b.key=="uno":
        for j in range(14):
            for t in (0,1):
                rect(p,u+79+6.15*j,v+61+22*t,3.4,7,"#b9c5cb",.6)
        rect(p,u+75,v+64,91,23,"#15242e",3)
        disc(p,u+82,v+70,1.8,"#5c7884")
        text(p,"328P",u+91,v+65,61,19,11,"#d7edec",True,mono=True)
        cx=u+125; cy=v+40
    elif b.key=="c3":
        rect(p,113,32,110,60,"#174b3a",3)
        rect(p,117,35,79,54,"#bacbd0",4,"#526c78",1.4)
        rect(p,120,38,73,48,"#dde5e8",3)
        text(p,"ESP32-C3",121,45,71,20,13,"#314751",True,mono=True)
        text(p,"MINI-1",121,64,71,15,10,"#56676b",True,mono=True)
        line(p,[(202,77),(202,40),(207,40),(207,80),(213,80),(213,40),(218,40),(218,77)],gold,2.6)
        rect(p,u+28,68,18,18,"#c5d6d5",2)
        disc(p,u+37,77,6.5,"#192e35")
    else:
        cx=133;cy=62
        p.save()
        p.translate(cx,cy)
        if b.key=="mega":p.rotate(45)
        for angle in range(4):
            for j in range(9):rect(p,-16+4*j,-25,1.9,7,"#dfe7e5",.4)
            p.rotate(90)
        rect(p,-20,-20,40,40,"#15232c",3,"#274657",1.4)
        disc(p,-14,-14,2,"#82939a")
        text(p,{"pico":"2040","mega":"2560","f103":"M3"}[b.key],-18,-9,36,18,12,"#c6dbd5",True,mono=True)
        p.restore()
    for j in range(4):
        yy=43+j*10
        xx=u+52 if not avr else u+64
        rect(p,xx,yy,11,5,"#c7d2d2",.9)
        rect(p,xx+2.4,yy,6.2,5,"#e8c163" if j%2 else "#394a55",.8)
    rect(p,u+28,38,18,18,"#c5d6d5",2)
    disc(p,u+37,47,6.5,"#ea6842" if avr else "#192e35")
    if b.key not in ("uno","c3"):
        xx=173
        rect(p,xx,41,21,13,"#95acb2",6)
        rect(p,xx+2,43,17,9,"#e1ecec",5)
        rect(p,xx,63,20,15,"#192936",2)
    disc(p,u+86,v+27,3,"#b0ffe2","#8ed1b2",1.5)
    if b.key=="uno":text(p,"UNO",cx-18,cy-12,44,24,15,"#cefbff",True)
    p.restore()
