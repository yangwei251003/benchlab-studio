"""Device-independent diagrams for user-defined carriers, not a product render."""
from __future__ import annotations
from .canvas import (QRectF, rect, text, disc, line, INK, TEAL, WHITE, BLUE, MUTE,
                     LEFT, RIGHT, RED, BLACK, AMBER, BORDER, draw_grid, color)
from .assembly import TYPES
from .io_plan import external, KINDS, logic_ma, aux_ma, lamp_color
from .targets import profile
from .board_art import board_art


def dial(p,x,y,r):
    import math
    disc(p,x,y+r*.08,r*1.09,"#d3dfda")
    disc(p,x,y,r,"#173e45","#7daba3",1.5)
    if r>24:
        for i in range(21):
            theta=math.radians(135+13.5*i)
            dx,dy=math.cos(theta)*r,math.sin(theta)*r
            h=.93 if i%5 else .84
            line(p,[(x+h*dx,y+h*dy),(x+.98*dx,y+.98*dy)],"#a3d6cb",2.5 if i%5==0 else 1.3)
    disc(p,x,y,r*.73,"#286862","#61ad97",1.1)
    line(p,[(x+r*.18,y-r*.21),(x+r*.48,y-r*.55)],"#ffffd9",max(2,r*.08))


def map_view(g,p,d):
    """Keep every input on a separate horizontal lane even at maximum capacity."""
    b=profile(d)
    def route(net,x,y,x2,label=""):
        g.cable(p,net,[(x,y),(x2,y)],label,wide=3)
    def chip(key,x,y,w,h,title,accent=TEAL,desc=""):
        hi=g.hover==("mod",key) or g.module==key
        r=rect(p,x,y,w,h,TEAL if hi else WHITE,8,TEAL if hi else BORDER,1.5)
        rect(p,x+5,y+6,4,h-12,WHITE if hi else accent,2)
        text(p,title,x+16,y,w-24,h*.58 if desc else h,19,WHITE if hi else INK,True,LEFT)
        if desc:text(p,desc,x+16,y+h*.52,w-22,h*.41,15,"#d1fff0" if hi else MUTE,False,LEFT)
        mod=g.m.modules[key]
        g.hit(r,"mod",key,mod["title"]+"\n"+mod["pins"]+"\n"+mod["role"])
    def net_label(key,x,y,w,s,h=26):
        hi=g.net==key or g.hover==("net",key)
        c=color(key)
        r=rect(p,x,y,w,h,c if hi else WHITE,6,c)
        text(p,s,x+4,y,w-8,h,15,WHITE if hi else c,True)
        g.hit(r,"net",key,"点击追踪 "+key)
    text(p,"信号路径   /   "+TYPES[g.v]+"版",26,12,550,48,30,INK,True,LEFT)
    text(p,"点击器件看用途  ·  点线或电源名定位端点",570,16,583,38,18,MUTE,False,RIGHT)
    rect(p,18,73,516,602,"#e9f2f0",15)
    rect(p,548,73,154,602,"#e2edea",15)
    rect(p,716,73,446,602,"#eaf0f5",15)
    text(p,"01   采样",30,80,192,40,21,TEAL,True,LEFT)
    text(p,"有效电平  /  上拉  /  主控脚" if d["inputs"] else "B10K 分压  /  ADC 引脚",234,80,284,40,16,MUTE,True,RIGHT)
    chip("host",556,83,138,60,b.short,BLUE,b.clock.removesuffix(" HSI")+" · 10 ms")
    chip("panel",556,600,138,60,TYPES[g.v]+"载板",TEAL,b.volts+" 逻辑")
    net_label(b.rail,565,158,120,b.rail_pin+" 逻辑")
    net_label("GND",565,192,120,"GND 共地")
    if d.get("hx711"):
        chip("CELL",556,234,138,52,d["hx711"]["label"],BLUE,"全桥 · 四线")
        for i,(net,pad) in enumerate(zip(("EXCP","EXCN","SIGP","SIGN"),("E+","E−","A+","A−"))):
            x=577+35*i
            g.cable(p,net,[(x,286),(x,349)],"",wide=2.8)
            net_label(net,x-16,304,32,pad)
        chip("HX711",556,349,138,59,"HX711",TEAL,"A × 128 · 10 Hz")
        net_label("DOUT",560,417,130,"PB10  DOUT")
        net_label("PD_SCK",560,451,130,"PB11  SCK")
        line(p,[(625,477),(625,493)],color("PD_SCK"),2.8)
        chip("CLKPD",556,493,138,39,"10k 下拉",AMBER)
        line(p,[(625,532),(625,547)],color("GND"),2.8)
        net_label("GND",570,547,110,"GND")
    elif not b.legacy:
        board_art(p,b,555,265,140,87)
        text(p,b.chip,554,356,142,32,17,INK,True,mono=True)
        text(p,b.cpu,554,385,142,30,15,MUTE,True)
        text(p,b.volts,554,415,142,24,15,TEAL,True)
    pot=d.get("pot")
    ystart=123
    pitch=min(76,(540-(96 if pot else 0))/max(1,len(d["inputs"])))
    if pot:
        cy=608 if d["inputs"] else 432
        if not d["inputs"]:
            dial(p,276,250,80)
            text(p,"CCW   ·   0",71,299,128,33,16,TEAL,True)
            text(p,"CW   ·   "+str(b.adc_max),361,299,148,33,16,TEAL,True)
            text(p,"顺时针增大   /   原码 0 – "+str(b.adc_max),42,343,466,36,19,INK,True)
            chip("host",282,528,225,74,b.short,BLUE,"ADC  ·  10 ms 采样")
            g.cable(p,"AIN",[(470,cy+11),(512,cy+11),(512,507),(409,507),(409,528)],"",wide=3)
            text(p,"同一主控逻辑电源供电",38,535,228,30,18,TEAL,True,LEFT)
            text(p,"不可接入外部电压",38,570,220,28,16,MUTE,True,LEFT)
        chip("POT",158,cy-29,125,65,pot["label"],TEAL,"B10K 线性旋钮")
        route(b.rail,89,cy-16,158,"CW")
        route("GND",89,cy+23,158,"CCW")
        net_label(b.rail,29,cy-29,60,b.rail)
        net_label("GND",29,cy+10,60,"GND")
        route("WIPER",283,cy+11,340,"W")
        chip("APROTECT",340,cy-8,92,38,"1 kΩ",AMBER)
        route("AIN",432,cy+11,548 if d["inputs"] else 470)
        net_label("AIN",451,cy-1,65,b.knob)
        text(p,"滑臂    /    串联限流    /    ADC",289,cy-39,235,27,15,MUTE,True)
        if not d["inputs"]:
            g.hit(QRectF(196,170,160,160),"mod","POT",g.m.modules["POT"]["pins"])
    for i,a in enumerate(d["inputs"]):
        key=a["id"];cy=ystart+(i+.5)*pitch;h=pitch-7
        signal=a["kind"] in ("beam","oc")
        chip(key,30,cy-h/2,193,h,a["label"],color(key),
             f"{key}   {a['ms']} ms" if h>=47 else "")
        if pitch<44:
            # Keep both junction and labels inside a single lane, even with 16 channels.
            route(key,223,cy,325,("低" if a["active"]=="low" else "高")+f" {a['ms']}ms")
            route(key,325,cy+10,548)
            line(p,[(325,cy+10),(325,cy-5),(339,cy-5)],color(key),2.5)
            disc(p,325,cy,3.7,color(key))
            chip("pr"+str(i+1),339,cy-15,79,20,f"R{i+1} "+("10k" if signal else "2k2"),AMBER)
            line(p,[(418,cy-5),(427,cy-5)],color(b.rail),2.5)
            net_label(b.rail,427,cy-14,42,b.rail,18)
            net_label(key,478,cy,52,a["pin"],19)
            continue
        # A T junction, not an in-line resistor. The branch terminates at a named supply.
        path=cy+12
        route(key,223,path,336,("低" if a["active"]=="low" else "高")+f" {a['ms']}ms")
        route(key,336,path,548)
        net_label(key,462,cy+3,64,a["pin"],19)
        line(p,[(336,path),(336,cy-9),(352,cy-9)],color(key),2.7)
        disc(p,336,path,4.8,color(key))
        chip("pr"+str(i+1),352,cy-21,97,24,f"R{i+1} "+("10k" if signal else "2k2"),AMBER)
        line(p,[(449,cy-9),(462,cy-9)],color(b.rail),2.6)
        net_label(b.rail,462,cy-20,53,b.rail,20)
    text(p,("CW 顺时针端  ·  W 滑臂  ·  CCW 逆时针端" if pot else "圆点为分支连接，上拉电阻接至 "+b.rail),20,678,513,34,16,MUTE,False,LEFT)
    text(p,"02   接口与输出",730,80,272,40,21,BLUE,True,LEFT)
    chip("power",732,125,156,49,"USB 限流",RED)
    route("USB",888,149,967,"5 V")
    # Separate debug bus, never imply that the probe powers the host.
    rect(p,967,125,180,49,"#dceae4",8)
    text(p,"主控 USB 口",972,125,169,49,17,TEAL,True)
    if b.legacy:
        chip("link",732,184,156,49,"ST-Link",BLUE)
        net_label("SWDIO",904,195,115,"PA13  DIO")
        net_label("SWCLK",1029,195,118,"PA14  CLK")
    else:
        text(p,b.tool,732,183,241,46,20,BLUE,True,LEFT)
        text(p,"USB   /   "+{"pico":"UF2","avr":"HEX","pio":"分区镜像"}[b.backend],981,183,165,46,17,TEAL,True,RIGHT)
    y=246
    if d["oled"]:
        chip("display",732,y,156,46,"OLED  0x3C",TEAL)
        net_label("SCL",904,y+10,115,b.scl+"  SCL")
        net_label("SDA",1029,y+10,118,b.sda+"  SDA")
        y+=57
    if external(d):
        chip("aux",732,y,158,47,"独立限流源",RED)
        net_label("EXT5",903,y+10,108,"外部 5 V")
        text(p,f"留 {aux_ma(d)} mA",1018,y,128,47,16,RED,True)
        y+=57
    if d["servo"]:
        chip("stop",732,y,152,47,"断电开关",RED)
        route("ACT5",884,y+23,988,"5 V")
        chip("cap",988,y,159,47,"并联 470 µF",RED)
        y+=56
        net_label("PWM",731,y+11,102,b.pwm+" PWM")
        chip("isolate",844,y,103,47,"RS1  1k",AMBER)
        route(d["servo"]["id"],947,y+23,987)
        chip(d["servo"]["id"],987,y,160,47,d["servo"]["label"],BLUE)
        y+=58
    for i,a in enumerate(d["leds"]):
        route(a["id"],732,y+20,860,a["pin"])
        chip("ledr"+str(i+1),860,y,105,40,f"RL{i+1}  1k",AMBER)
        route("LAMP"+str(i+1),965,y+20,1004)
        chip(a["id"],1004,y,143,40,a["label"],lamp_color(a))
        y+=48
    if y<577:
        text(p,"供电与调试",734,y+12,407,35,19,INK,True,LEFT)
        note=("SWD 仅在确认 VTref 为参考输入后才接。\n使用 USB 时切勿再接探针供电输出。" if b.legacy
              else b.boot+(" 只用兼容 5 V 的模块。" if b.rail=="5V" else " GPIO 不接 5 V。"))
        text(p,note,734,y+52,409,67,17,MUTE,False,LEFT,wrap=True)
    text(p,"高电流回路走板外端子" if external(d) else "请先核对引脚方向和电压",728,678,422,34,16,MUTE,False,RIGHT)
    text(p,"示意  ·  逐线图为准",551,678,165,34,15,TEAL,True)


def _badge(g,p,key,x,y,w,h):
    m=g.model.modules[key]
    r=QRectF(x,y,w,h)
    g.hit(r,"mod",key,m["title"]+"\n"+m["role"]+"\n"+m["check"])
    if key==g.selected or g.hover==("mod",key):
        rect(p,x-3,y-3,w+6,h+6,None,8,"#f4a82e",4)


def _carrier(g,p,x,y,w,h):
    m=g.model;bb=g.v=="bb"
    rect(p,x+2,y+6,w,h,"#ccd9d3",9)
    rect(p,x,y,w,h,"#fcfcfa" if bb else "#116552",9,"#c8d5d2" if bb else "#0c4439",2)
    if bb:
        for r in range(5):
            for c in range(m.cols):
                disc(p,x+13+(w-26)*c/(m.cols-1),y+10+r*(h-20)/4,1.7,"#5a6b70")
    else:
        sx,sy=m.pcb["size"]
        xy=lambda a,b:(x+w*a/sx,y+h*b/sy)
        for net,a,b,c,e in m.traces:line(p,[xy(a,b),xy(c,e)],"#54a181",1.3)
        for net,a,b,*_ in m.contacts:disc(p,*xy(a,b),2.4,"#eac675","#e8d8a0",.8)
    _badge(g,p,"panel",x,y,w,h)


def _electronics(g,p,d):
    b=profile(d)
    rect(p,32,587,1136,182,"#e6efeb",17,BORDER,1.5)
    rect(p,48,616,143,93,"#fbfdfb",12,BORDER)
    rect(p,99,605,42,21,"#61737c",3)
    text(p,"USB",53,633,130,33,21,INK,True)
    text(p,"5 V   LOGIC",53,665,130,26,15,MUTE,True)
    _badge(g,p,"power",48,605,143,105)
    line(p,[(190,661),(235,661)],"#48626a",7)
    for i,c in enumerate((RED,BLACK,BLUE,TEAL)):
        y=643+i*12
        line(p,[(400,y),(489,y)],c,3)
    line(p,[(190,661),(253,661)],"#48626a",7)
    board_art(p,b,205,603,240,118)
    _badge(g,p,"host",209,614,221,95)
    _carrier(g,p,488,620,368,84)
    text(p,"限流供电",46,718,146,34,16,MUTE,True)
    text(p,b.name,215,718,220,34,18,INK,True)
    text(p,TYPES[g.v]+"  ·  逻辑转接",485,718,371,34,18,INK,True)
    x=880
    if d["oled"]:
        rect(p,x,617,156,91,"#214c7d",7)
        rect(p,x+12,625,132,74,"#082732",5)
        text(p,"SSD1306",x+14,633,128,28,18,"#93ffff",True,mono=True)
        text(p,"128 × 64",x+14,664,128,26,17,"#cae8fc",False,mono=True)
        _badge(g,p,"display",x,617,156,91)
        text(p,"I²C  显示",x,718,156,34,16,MUTE,True)
        x+=172
    if external(d):
        rect(p,x,615,94,96,"#36505c",9)
        for j,c in enumerate(("#d9583c","#152d38")):
            rect(p,x+7+42*j,625,38,50,c,5)
            disc(p,x+26+42*j,650,11,"#a8b8b9")
            line(p,[(x+19+j*42,650),(x+33+j*42,650)],INK,3)
        text(p,"5 V",x+2,677,90,28,17,WHITE,True)
        _badge(g,p,"aux",x,615,94,96)
        text(p,"独立电源",x-2,718,98,34,16,MUTE,True)
    elif b.legacy:
        rect(p,x,621,94,82,INK,9)
        text(p,"SWD",x,625,94,72,18,WHITE,True,mono=True)
        _badge(g,p,"link",x,621,94,82)
        text(p,"ST-Link",x,718,94,34,16,MUTE,True)
    else:
        text(p,b.rail_pin,x,624,106,46,19,TEAL,True)
        text(p,"逻辑电源",x,663,106,34,16,MUTE,False)


def channels(d):
    bridge=[dict(id="CELL",label=d["hx711"]["label"],kind="bridge",pin="HX711")] if d.get("hx711") else []
    knob=[dict(id="POT",label=d["pot"]["label"],kind="pot",pin=d["pot"]["pin"])] if d.get("pot") else []
    return bridge+knob+d["inputs"]+d["leds"]+([d["servo"]] if d["servo"] else [])


def _scene(g,p,d):
    layout=d.get("layout",{})
    width,height=layout.get("width",600),layout.get("height",350)
    scale=min(734/width,400/height)
    def xy(x,y):return 438+(x-width/2)*scale,325+(y-height/2)*scale
    rect(p,31,85,816,483,"#d6e1dc",18)
    rect(p,31,78,816,483,"#ebf1e9",18,"#c4d4cf",2)
    for x in (52,824):
        for y in (97,542):
            disc(p,x,y,7,"#a8b9b4",WHITE)
            line(p,[(x-3,y),(x+3,y)],"#55716f",2)
    zone_labels=[]
    for i,(s,x,y,w,h) in enumerate(layout.get("zones",[])):
        u,v=xy(x,y)
        a,b=w*scale,h*scale
        rect(p,u,v,a,b,("#d5e7e1","#e2e9dd","#e1e7ee","#f1e8d7")[i%4],8,"#93afa7",1.8)
        if g.show_names:zone_labels.append((s,u,v,a,b))
    for x,y,u,v in layout.get("paths",[]):
        line(p,[xy(x,y),xy(u,v)],"#789991",3,True)
    points={k:xy(x,y) for k,x,y in layout.get("nodes",[])}
    devices=channels(d)
    count=len(devices)
    if not points:
        n=round(count**.5*1.25) or 1
        rows=(count+n-1)//n
        for i,a in enumerate(devices):
            points[a["id"]]=(50+775*(i%n+.5)/n,120+390*(i//n+.5)/rows)
        note="功能分区  ·  自动排列"
    else:
        missing=[a["id"] for a in devices if a["id"] not in points]
        for i,k in enumerate(missing):points[k]=(80+702*(i+.5)/len(missing),528)
        note=f"布置参考  {width} × {height} mm"+("  ·  缺项自动排列" if missing else "")
    text(p,note,47,14,788,48,24,INK,True,LEFT)
    text(p,TYPES[g.v]+"版  /  装置俯视",861,14,302,48,22,TEAL,True,RIGHT)
    rect(p,862,78,305,483,WHITE,13,BORDER,1.5)
    pitch=min(57,460/count)
    placed=[]
    for i,a in enumerate(devices):
        key=a["id"];u,v=points[key];x,y=u,v
        # When the project puts two actuators together retain the anchor with a leader.
        for dx,dy in ((0,0),(45,0),(-45,0),(0,49),(0,-49),(45,49),(-45,49),(48,-49),(-48,-49),
                      *((xx-u,yy-v) for yy in range(117,530,52) for xx in range(77,804,56))):
            if 63<=u+dx<=813 and 110<=v+dy<=532 and all((u+dx-s)**2+(v+dy-t)**2>=45**2 for s,t in placed):
                x,y=u+dx,v+dy;break
        if (x,y)!=(u,v):
            line(p,[(x,y),(u,v)],MUTE,1.6);disc(p,u,v,3,INK)
        placed.append((x,y))
        kind=a.get("kind","servo" if a==d.get("servo") else "lamp")
        tint=BLUE if kind=="servo" else lamp_color(a) if kind=="lamp" else TEAL if kind in ("oc","beam") else AMBER
        rect(p,x-17,y-13,36,33,"#c4d3ce",5)
        if kind=="bridge":
            rect(p,x-21,y-9,42,18,"#7d9aa2",4,INK,1)
            for dx in (-14,14):disc(p,x+dx,y,3.5,"#e2eced",INK,.8)
            rect(p,x-7,y-6,14,12,TEAL,2,WHITE,.9)
            line(p,[(x-4,y),(x-1,y-3),(x+2,y+3),(x+4,y)],WHITE,1.4)
        elif kind=="pot":
            dial(p,x,y,17)
        elif kind=="beam":
            line(p,[(x-15,y),(x+15,y)],RED,2,True)
            for off in (-16,7):
                rect(p,x+off,y-12,10,25,BLACK,3)
                disc(p,x+off+5,y,3.4,"#e38768" if off<0 else "#75cde1")
        elif kind=="servo":
            rect(p,x-18,y-14,36,30,"#2864a5",5)
            disc(p,x-5,y,10,WHITE)
            line(p,[(x-7,y),(x+15,y)],WHITE,6)
            disc(p,x-6,y,3,INK)
        elif kind=="limit":
            rect(p,x-17,y-8,34,22,"#27343b",4)
            disc(p,x+9,y+1,3,"#abc3bf")
            line(p,[(x-15,y-8),(x+17,y-17)],"#75858e",4)
            disc(p,x+17,y-17,4,INK)
        else:
            rect(p,x-14,y-14,28,28,INK,5)
            disc(p,x,y,10,tint,WHITE,1.7)
        if g.show_names:
            disc(p,x-16,y-15,12,tint,WHITE,1.4)
            text(p,i+1,x-27,y-26,22,22,14,WHITE,True)
        _badge(g,p,key,x-23,y-22,45,44)
        top=89+i*pitch
        if g.selected==key:rect(p,871,top,282,pitch-2,"#e4f4ee",7)
        disc(p,889,top+pitch/2,10,tint)
        text(p,i+1,879,top+pitch/2-10,20,20,13,WHITE,True)
        text(p,a["label"],909,top,161,pitch,18,INK,True,LEFT)
        text(p,a["pin"],1075,top,70,pitch,17,tint,True,RIGHT,mono=True)
        _badge(g,p,key,876,top,277,pitch-2)
    # Small zones can be narrower than an icon. Move their tags clear of devices.
    blocked=[QRectF(x-29,y-29,58,54) for x,y in placed]
    for tag,u,v,a,b in zone_labels:
        width=min(160,max(51,len(tag)*17+12))
        x=max(45,min(820-width,u+(a-width)/2))
        # Prefer a short vertical leader. Dense layouts may require a label
        # outside the zone, including beyond a second row of nearby symbols.
        preferred=(v+4,v+b-29,v-33,v+b+8,v-66,v+b+41,v+34,v+b-59,v+b+74,v-99)
        candidates=[(x,y) for y in preferred]
        candidates+=sorted(((xx,yy) for yy in range(90,531,27) for xx in range(47,821-width,32)),
            key=lambda xy:(xy[0]-x)**2+(xy[1]+12-v-b/2)**2)
        for x,y in candidates:
            box=QRectF(x,y,width,24)
            if y<85 or y>530 or any(r.intersects(box) for r in blocked):continue
            if y+24<v or y>v+b or x+width<u or x>u+a:
                line(p,[(x+width/2,y+12),(u+a/2,min(v+b,max(v,y+12)))],MUTE,1.4)
            rect(p,x,y,width,24,"#f8faf6",5,"#bdcec7")
            text(p,tag,x+2,y,width-4,24,16,"#315756",True)
            blocked.append(box)
            break
    _electronics(g,p,d)
    text(p,"结构示意  ·  点编号查看用途，近看载板查看器件。通道位置与安装公差需实物复核。",39,766,1130,34,15,MUTE,False,LEFT)


def _detail(g,p,d):
    m=g.model;bb=g.v=="bb"
    text(p,TYPES[g.v]+"   /   载板近看",37,15,491,50,28,INK,True,LEFT)
    text(p,"元件面   ·   点器件查引脚  /  在线路页确认完整接法",538,18,621,45,18,MUTE,False,RIGHT)
    x,y,w,h=47,125,1105,270
    _carrier(g,p,x,y,w,h)
    def xy(hole):
        if bb:return x+13+(w-26)*(int(hole[1:])-1)/(m.cols-1),y+10+"ABCDE".index(hole[0])*(h-20)/4
        _,u,v,_=m.pin_info[m.pads[hole]]
        width,height=m.pcb["size"]
        return x+w*u/width,y+h*v/height
    if bb:
        for i in m.active("bb"):
            wire=m.lines[i]
            if wire["scope"]!="bb":continue
            u,v=xy(wire["src"][1:]);a,b=xy(wire["dst"][1:])
            c=color(wire["net"])
            line(p,[(u,v),(a,b)],c,4)
            for sx in (u,a):disc(p,sx,v,4.5,c,WHITE,1.5)
    for hole,ref in m.pads.items():
        u,v=xy(hole)
        net=m.pin_info[ref][0]
        disc(p,u,v,6.4,"#e1b869" if not bb else color(net),WHITE,1.4)
        disc(p,u,v,2.8,INK)
    lamps={v["id"]:lamp_color(v) for v in d["leds"]}
    for wire in m.lines:
        if wire.get("via"):
            key=wire["via"];a=wire["src"][1:];b=wire["dst"][1:]
            u,v=xy(a);s,t=xy(b);mid=(u+s)/2
            line(p,[(u,v),(s,t)],"#92988e",4)
            if a[0]=="E":
                disc(p,mid,v,9,lamps[key],INK if bb else WHITE,1.7)
                disc(p,mid-3,v-4,2.5,WHITE)
                text(p,key,mid-32,408,64,28,14,INK,True,mono=True)
                _badge(g,p,key,mid-30,407,60,28)
            else:
                span=min(s-u-4,58)
                rect(p,mid-span/2,v-8,span,16,"#ddbd7a",4,"#6f5930",1.5)
                for j in (-.27,-.11,.055,.33):line(p,[(mid+span*j,v-6),(mid+span*j,v+6)],"#77634b",2.1)
                text(p,m.pads[a].split(".")[0],mid-(s-u)/2,v-41,s-u,26,17,INK if bb else WHITE,True)
            _badge(g,p,key,u-4,v-12,s-u+8,24)
    # Use the exact host terminals for both carriers, including adjacent power, bus and output leads.
    inputs={c["id"] for c in d["inputs"]}
    host=[s for s in m.lines if s["src"].startswith("host:") and s["dst"].startswith("@A")]
    lanes=[0,0]
    for wire in sorted(host,key=lambda s:xy(s["dst"][1:])[0]):
        u,v=xy(wire["dst"][1:])
        pin=wire["src"][5:];net=wire["net"]
        ink=INK if net=="GND" else RED if net in ("3V3","5V") else BLUE if net in lamps else TEAL
        if pin=="3V3(OUT)":pin="3V3"
        width=40 if len(pin)>3 else 31
        lane=0 if u-width/2>lanes[0]+1 else 1
        lanes[lane]=u+width/2
        py=96-28*lane
        line(p,[(u,py+21),(u,v-7)],ink,1.35)
        rect(p,u-width/2,py,width,21,WHITE,4)
        text(p,pin,u-width/2,py,width,21,15,ink,True,mono=True)
        who={"GND":"host","3V3":"host","5V":"host","SDA":"display","SCL":"display",
             "DOUT":"HX711","PD_SCK":"HX711","PWM":"isolate","AIN":"POT"}.get(net,net)
        if who in m.modules:_badge(g,p,who,u-width/2,py,width,21)
        if net in inputs:
            text(p,net,u-23,408,46,28,14,INK,True,mono=True)
            _badge(g,p,net,u-23,407,46,28)
    text(p,"上方为主控端子，下方标出输入和指示灯 ID。图形横纵比例已调整，电阻色环仅为示意。",47,454,1111,35,18,MUTE,False,LEFT)
    parts=["host","power"]+(["link"] if "link" in m.modules else [])+(["display"] if d["oled"] else [])+(["aux"] if external(d) else [])
    if d["servo"]:parts+=["stop","cap",d["servo"]["id"]]
    if d.get("hx711"):parts+=["HX711","CELL"]
    if d.get("pot"):parts+=["POT","APROTECT"]
    ncols=5 if len(parts)>8 else 4
    pitch=1132/ncols
    for i,key in enumerate(parts):
        u=44+pitch*(i%ncols);v=510+115*(i//ncols)
        m0=m.modules[key]
        rect(p,u,v,pitch-19,96,WHITE,12,BORDER,1.5)
        text(p,m0["label"],u+14,v+6,pitch-48,31,19,TEAL,True,LEFT)
        text(p,m0["pins"],u+14,v+38,pitch-48,52,15,INK,False,LEFT,wrap=True)
        _badge(g,p,key,u,v,pitch-19,96)
    tail="下载探针的供电输出保持悬空。" if profile(d).legacy else "USB 单独给主控供电，避免从模块反向馈电。"
    text(p,"板外连接  /  "+("驱动负载独立供电，星形接地，" if external(d) else "核对电压后再通电，")+tail,46,736,1105,44,18,MUTE,True,LEFT)


def exterior(g,p,d):
    draw_grid(p,g.cw,g.ch)
    if g.angle=="detail":_detail(g,p,d)
    else:_scene(g,p,d)
