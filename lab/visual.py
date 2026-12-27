"""Clickable, schematic views of generated projects. Positions come from actual connections."""
from __future__ import annotations
import math

from .canvas import (QRectF, rect, text, disc, line, pen, INK, TEAL, WHITE, BLUE, MUTE,
                     LEFT, RIGHT, RED, BLACK, AMBER, BORDER, draw_grid, color)
from .spec import COLORS, SENSORS, validate
from .workspace import read_json
from .assembly import TYPES


def definition(m):
    if m.kind!="generic":return None
    if (m.path/"io.json").is_file():
        from .io_plan import Backplane
        c=Backplane(read_json(m.path/"io.json"))
        if c.assembly!=m.data or c.board!=m.pcb:raise ValueError("图纸与 I/O 定义不同，请重新生成后核对。")
        return c.spec
    if not (m.path/"circuit.json").exists():return None
    try:
        from .circuit import Circuit
        c=Circuit(read_json(m.path/"circuit.json"))
        if c.assembly==m.data and c.board==m.pcb:return c.spec
    except (ValueError,TypeError,KeyError,OSError):pass
    return None


def map_view(g,p,d):
    """A controller, supply and signal chain, with a dedicated row per output."""
    if d["type"]=="io":
        from .io_visual import map_view as io_map
        return io_map(g,p,d)
    if d["type"]=="harness":return carrier_map(g,p,d)
    N=lambda *a,**kw:g.node(p,*a,**kw)
    C=lambda *a,**kw:g.cable(p,*a,**kw)
    text(p,"电路路径   /   "+TYPES[g.v]+"版",38,18,765,48,31,INK,True,LEFT)
    text(p,"选择部件或网络追线",810,18,330,48,20,MUTE,True,RIGHT)
    if d["type"]=="divider":
        from .fixture import sweep
        value=sweep(d)
        N("source",28,214,176,114,"OUT / GND",BLUE)
        N("scope",936,214,208,114,"V / COM",TEAL)
        N("r1",266,183,185,92,f"{d['top']} Ω",AMBER,"R1 · 上臂")
        N("r2",503,369,176,89,f"{d['bottom']} Ω",AMBER,"R2 · 下臂")
        C("IN",[(204,229),(266,229)],"IN")
        C("OUT",[(451,229),(936,229)],"OUT")
        C("OUT",[(591,229),(591,369)])
        C("GND",[(116,328),(116,536),(1040,536),(1040,328)])
        text(p,"GND",217,498,106,36,20,color("GND"),True)
        C("GND",[(591,458),(591,536)])
        if d["load"]:
            N("r3",725,369,177,89,f"{d['load']} Ω",AMBER,"R3 · 负载")
            C("OUT",[(814,229),(814,369)])
            C("GND",[(814,458),(814,536)])
        N("panel",351,606,465,88,"OUT 对地测量 · 高输入阻抗",TEAL,"直流电压档")
        text(p,f"输入 {d['mv']/1000:g} V      /      空载 {value['no_load']:.4g} V      /      当前输出 {value['vout']:.4g} V",100,90,980,55,24,TEAL,True)
        return
    if d["type"]=="rc":
        N("source",40,238,197,128,"OUT / GND",BLUE)
        N("scope",927,238,211,128,"CH1 / GND",TEAL)
        N("r1",359,212,217,91,f"{d['r']} Ω",AMBER,"R1 · 串联")
        N("c1",587,403,214,87,f"{d['nf']} nF",BLUE,"C1 · 并联")
        C("IN",[(237,257),(359,257)],"IN")
        C("OUT",[(576,257),(927,257)],"OUT")
        C("OUT",[(694,257),(694,403)])
        C("GND",[(146,366),(146,570),(1030,570),(1030,366)],"公共地")
        C("GND",[(694,490),(694,570)])
        N("panel",383,614,407,75,"电容引脚间距 2.54 mm",TEAL,"元件面朝上")
        text(p,"0–3.3 V 阶跃输入    ·    取 R1 与 C1 的公共端作输出",70,97,1020,49,22,TEAL,True)
        return

    mode=d["input"]["kind"]
    N("power",26,96,198,82,"5 V  /  限流",RED)
    N("link",26,354,198,106,"参考电压仅接输入",BLUE)
    rect(p,317,87,225,569,"#f2f9f6",15,"#bdd7cd",2)
    N("host",317,87,225,119,"3.3 V  /  8 MHz",TEAL,"STM32F103")
    C("USB",[(224,131),(317,131)],"USB")
    for i,(net,pin) in enumerate([("SWDIO","PA13"),("SWCLK","PA14"),("3V3","3V3"),("GND","GND")]):
        y=292+65*i
        start=[(224,367+24*i),(257+10*i,367+24*i),(257+10*i,y),(349,y)]
        C(net,start)
        text(p,pin+"   "+("VTref*" if net=="3V3" else net),358,y-15,177,31,21,color(net),True,LEFT,True)
    text(p,"调试与参考地",338,220,185,42,19,MUTE,True)
    text(p,"GPIO   /   推挽",342,575,176,45,19,TEAL,True)
    N("panel",28,582,226,89,"按孔位装配",TEAL)
    text(p,"* 仅确认 VTref 为输入后连接",26,674,455,36,17,MUTE,False,LEFT)
    if mode!="none":
        label="KEY" if mode=="button" else "SENSE"
        if mode=="light":
            N("light",688,95,177,83,"上臂 · 感光",AMBER,"R7 光敏")
            N("bias",960,95,183,83,"下臂 · 10 kΩ",TEAL,"R6")
            C("3V3",[(688,135),(542,135)],"3V3")
            C("GND",[(1052,178),(1052,207),(1138,207)],"GND")
            C(label,[(865,135),(960,135)])
            C(label,[(909,135),(909,236),(542,236)],d["input"]["pin"]+"  ·  ADC")
        else:
            N("key" if mode=="button" else "pot",800,92,238,97,
              "常开 · 按下接地" if mode=="button" else "B10K · 滑臂取样",TEAL,SENSORS[mode])
            C(label,[(542,151),(800,151)],d["input"]["pin"]+"   "+label)
            C("GND",[(1038,151),(1145,151)],"GND")
            if mode=="pot":C("3V3",[(920,92),(920,75),(1051,75)],"3V3")
    else:text(p,"定时控制   /   无外部输入",638,119,463,69,26,TEAL,True)
    x=542
    height=min(114,387/max(len(d["outputs"]),1))
    top=274+(400-height*len(d["outputs"]))/2
    for i,out in enumerate(d["outputs"]):
        y=top+height*(i+.5)
        name="OUT"+str(i+1)
        n=f"A{i+1}_LED"
        tint=COLORS[out["color"]][1]
        C(name,[(x,y),(744,y)],out["pin"]+"   "+name)
        N("r"+str(i+1),744,y-31,121,62,"",AMBER,f"R{i+1} 1k")
        C(n,[(865,y),(916,y)])
        N("led"+str(i+1),916,y-32,166,64,out["label"],tint,f"D{i+1} · {COLORS[out['color']][0]}灯")
        C("GND",[(1082,y),(1126,y)])
    C("GND",[(1126,top+height*.5),(1126,699),(984,699)],"GND")
    for i in range(len(d["outputs"])):disc(p,1126,top+height*(i+.5),5,color("GND"))
    text(p,"同名网络相连   ·   电阻 → A 正极 → K 负极 → GND",402,693,554,34,18,MUTE,False,LEFT)


def exterior(g,p,d):
    """Plan view. No claim to CAD footprint accuracy."""
    if d["type"]=="io":
        from .io_visual import exterior as io_exterior
        return io_exterior(g,p,d)
    if d["type"]=="harness":return carrier_exterior(g,p,d)
    draw_grid(p,g.cw,g.ch)
    bb=g.v=="bb"
    detail=g.angle=="detail"
    controller=d["type"]=="controller"
    show=g.show_names
    def box_hit(key,x,y,w,h):
        m=g.model.modules[key]
        if g.selected==key or g.hover==("mod",key):rect(p,x-5,y-5,w+10,h+10,None,12,"#06ad84",4)
        g.hit(QRectF(x-5,y-5,w+10,h+10),"mod",key,m["title"]+"\n"+m["role"])
    text(p,"装配示意   /   "+TYPES[g.v]+("   ·   板上元件" if detail else "   ·   系统全貌"),
         39,16,778,53,29,INK,True,LEFT)
    text(p,"结构示意，非等比例",833,16,322,53,20,MUTE,False,RIGHT)
    x0=68 if detail else 399
    surface=WHITE if bb else "#14675a"
    subtle=MUTE if bb else "#c2ead6"
    width=1151-x0
    rect(p,x0+3,190,width,426,"#c9d9d7",22)
    rect(p,x0,182,width,426,surface,22,"#bbd2cf" if bb else "#0d544a",2)
    box_hit("panel",x0,182,width,426)
    if bb:
        rect(p,x0+8,426,width-16,39,"#e8efee",5,"#d4dede")
        for i in range(2):
            for j,c in enumerate(["#f19594","#94c4e1"]):
                y=(205 if i==0 else 567)+16*j
                line(p,[(x0+23,y),(x0+width-23,y)],c,2)
        text(p,"A – E 同列相连    ·    中槽隔离",x0+width*.32,520,width*.64,26,16,MUTE,True,RIGHT)
    else:
        text(p,"BENCHLAB    /    SIGNAL BOARD",x0+35,532,width-75,54,21,"#e5f8ef",True,LEFT,True)
    maxcol=max(int(h[1:]) for h in g.model.pads)
    pitch=(width-85)/(maxcol+1)
    def xy(hole):
        return x0+43+int(hole[1:])*pitch,277+31*(ord(hole[0])-65)
    if bb:
        for i in range(1,maxcol+1):
            x,y=xy("A"+str(i))
            if not any(h[1:]==str(i) and h[0]=="A" for h in g.model.pads) or detail:text(p,str(i),x-pitch/2,237,pitch,24,15,MUTE,True,mono=True)
            for h in range(5):
                y0=y+31*h
                rect(p,x-4,y0-4,8,8,"#b7c8c9",1)
                rect(p,x-3,y0-3,6,6,"#738c8d",1)
                rect(p,x-3,y0+194,6,6,"#b1c2c2",1) if h<3 else None
    else:
        for net,xx,yy,u,v in g.model.traces:
            conv=lambda x,y:(x0+43+(1+(x-4)/2.54)*pitch,277+(y-6)/3.81*31)
            line(p,[conv(xx,yy),conv(u,v)],"#7ac4a0",6)
    for hole,pad in g.model.pads.items():
        x,y=xy(hole);n=g.model.pin_info[pad][0]
        disc(p,x,y,9,"#ffd17a" if not bb else "#e4f2ee",color(n),2)
        disc(p,x,y,3,BLACK)
        if show and not bb and hole[0]=="A" and detail:
            text(p,pad.split(".")[0],x-pitch*.55,y-42,pitch*1.1,29,17,"#f2feef",True)
    # Wires entering the board, ordered by the actual assembly list.
    ports=[g.model.lines[i] for i in g.model.active(g.v) if not g.model.lines[i].get("via") and
           not g.model.lines[i]["src"].startswith("@") and g.model.lines[i]["dst"].startswith("@")]
    if not detail:
        if controller:
            x,y=66,222
            rect(p,x+3,y+8,237,339,"#c0d0cc",18)
            rect(p,x,y,237,339,"#116690",18,"#1b5173",2)
            for a in (x+16,x+219):
                for i in range(20):disc(p,a,y+18+15.8*i,5,"#fdcd76","#143d54",2)
            rect(p,x+88,y-10,62,38,"#dce6eb",4,"#6c7d88",2)
            rect(p,x+61,y+94,116,100,"#203443",5,"#587282",3)
            for i in range(17):
                for u in (x+56,x+182):line(p,[(u,y+99+5*i),(u+3,y+99+5*i)],"#aabecc",2)
            text(p,"STM32",x+66,y+118,103,29,23,WHITE,True,mono=True)
            text(p,"F103",x+65,y+144,105,29,18,"#b0d9f0",True,mono=True)
            text(p,"引脚按功能重排",x+21,y+275,194,40,18,WHITE,True)
            box_hit("host",x,y,237,339)
            line(p,[(184,159),(184,212)],BLACK,12)
            rect(p,50,88,258,70,WHITE,13,BORDER,2)
            text(p,"USB   /   5 V",51,91,256,65,24,INK,True)
            box_hit("power",50,88,258,70)
            for i,c in enumerate(["SWCLK","SWDIO","GND","3V3"]):
                dx=118+39*i;line(p,[(dx,561),(dx,642)],color(c),6)
            rect(p,49,642,262,88,"#213f50",14)
            text(p,"ST-Link   /   SWD",61,651,237,45,22,WHITE,True)
            text(p,"VTref 须核对",61,693,235,28,16,"#bfdbec",True)
            box_hit("link",49,642,262,88)
        else:
            tools=[("source","阶跃信号源","0 – 3.3 V"),("scope","示波器","CH1  /  高阻")]
            if d["type"]=="divider":
                from .fixture import sweep
                tools=[("source","限流直流源","正极  /  公共地"),("scope","万用表","V  /  COM")]
                volts=[d["mv"]/1000,sweep(d)["vout"]]
            for i,(key,title,detail_text) in enumerate(tools):
                y=173+264*i
                rect(p,53,y,246,186,"#203b48",17)
                rect(p,72,y+19,208,69,"#102a33",8)
                pts=[(81,y+70),(130,y+70),(130,y+36),(263,y+36)] if not i else [
                    (84+j,y+71-42*(1-math.exp(-j/44))) for j in range(187)]
                if d["type"]=="divider":text(p,f"{volts[i]:.5g} V",73,y+21,205,62,29,"#71daa9",True,mono=True)
                else:line(p,pts,"#71daa9",4)
                text(p,title,55,y+89,240,47,22,WHITE,True)
                text(p,detail_text,55,y+132,240,31,19,"#b1d0c5",True)
                box_hit(key,53,y,246,186)
    wired=[w for w in ports if w["src"].split(":")[0] not in ("key","pot")]
    for i,w in enumerate(wired):
        key=w["src"].split(":")[0]
        x,y=xy(w["dst"][1:])
        c=color(w["net"])
        if key in ("key","pot"):continue
        if not detail:
            sy=253+32*i if controller else (225 if key=="source" else 489)+(58 if w["net"]=="GND" else 0)
            dx=323+10*i
            my=100+10*i
            tx=x+20 if not controller and w["dst"] in ("@B8","@B11") else x
            route=[(298,sy),(dx,sy),(dx,my),(tx,my),(tx,y),(x,y)]
            line(p,route,"#f5f9f9",8)
            line(p,route,c,4.5)
            disc(p,x,y,5,c)
            if controller:
                rect(p,243,sy-12,60,24,"#15435d",6)
                text(p,w["src"].split(":")[-1],242,sy-13,62,26,16,WHITE,True,mono=True)
            disc(p,299,sy,5,c,WHITE,1.5)
        if show:
            px=x0+(i+.5)*width/len(wired)
            name=w["src"].split(":")[-1]
            ly=635 if detail else 648
            if d["type"]=="divider":name=("电源 " if key=="source" else "表笔 ")+name
            elif not controller:name=("信号 " if key=="source" else "探头 ")+name
            rect(p,px-width/(2*len(wired))+6,ly,width/len(wired)-12,64,WHITE,10,BORDER)
            text(p,name,px-width/(2*len(wired))+10,ly+3,width/len(wired)-20,28,19,INK,True)
            text(p,("孔 "+w["dst"][1:] if bb else g.model.pads[w["dst"][1:]]),
                 px-width/(2*len(wired))+10,ly+31,width/len(wired)-20,28,17,c,True)
    if controller and d["input"]["kind"] in ("button","pot"):
        key="key" if d["input"]["kind"]=="button" else "pot"
        cx=x0+97
        for j,w in enumerate([w for w in ports if w["src"].startswith(key+":")]):
            x,y=xy(w["dst"][1:])
            line(p,[(x,y),(x,410+j*8),(cx-22+j*24,410+j*8),(cx-22+j*24,480)],color(w["net"]),4)
        rect(p,cx-53,470,106,77,"#3d454d",9)
        disc(p,cx,507,27,"#ecad49" if key=="key" else "#95aed4",BLACK,3)
        if key=="pot":line(p,[(cx,507),(cx+15,488)],WHITE,5)
        box_hit(key,cx-53,470,106,77)
        if show:text(p,SENSORS[d["input"]["kind"]],cx+65,477,121,56,18,subtle,True,LEFT)
    for i in g.model.active(g.v):
        w=g.model.lines[i]
        if "via" not in w:
            if w["scope"]=="bb":
                x,y=xy(w["src"][1:]);u,v=xy(w["dst"][1:])
                bridge=465 if w["src"][1]=="E" else 290
                line(p,[(x,y),(x,bridge),(u,bridge),(u,v)],"#41546a",4)
            continue
        key=w["via"]
        x,y=xy(w["src"][1:]);u,v=xy(w["dst"][1:]);cx=(x+u)/2
        line(p,[(x,y),(u,v)],"#9aa8b2",6)
        if key.startswith("led"):
            j=int(key[3:])-1
            c=COLORS[d["outputs"][j]["color"]][1]
            disc(p,cx,y,23,"#374553")
            disc(p,cx,y-4,20,c,"#fff9e7",2)
            disc(p,cx-6,y-11,5,"#aaffffff")
            box_hit(key,cx-25,y-28,50,52)
            if show:text(p,f"D{j+1}",cx-38,y+23,76,27,19,subtle,True)
        elif key in ("c1","light"):
            disc(p,cx,y,22,"#e9aa49","#ac7534",3)
            if key=="light":line(p,[(cx-12,y-10),(cx+10,y-8),(cx-11,y),(cx+11,y+7),(cx-9,y+10)],"#783a22",3)
            box_hit(key,cx-24,y-24,48,48)
            if show:text(p,g.model.title(key,g.v),cx-54,y+22,108,25,17,subtle,True)
        else:
            width_r=min(91,(u-x)*.81)
            rect(p,cx-width_r/2,y-12,width_r,24,"#ecd399",9,"#9b7734",1.6)
            value=1000 if controller else d.get("r",0)
            if key=="bias":value=10000
            if d["type"]=="divider":value=d[{"r1":"top","r2":"bottom","r3":"load"}[key]]
            text(p,(f"{value/1000:g}k" if value>=1000 else str(value)),cx-width_r/2,y-11,width_r,22,15,"#593819",True,mono=True)
            box_hit(key,cx-width_r/2,y-12,width_r,24)
            if show:text(p,g.model.title(key,g.v),cx-48,y+15,96,27,18,subtle,True)
    text(p,"装配位置示意  ·  详细孔位和正负极请点「逐线装配」",x0,743,width,37,19,MUTE,True)



def carrier_map(g,p,d):
    from .harness import limits,projection,MODES
    info=limits(d)
    ports=projection(d)
    title=TYPES[g.v]+"   /   端点与方向"
    text(p,title,33,17,508,48,30,INK,True,LEFT)
    text(p,f"{info['mv']/1000:g} V   ·   声明负载 {info['demand']} / {info['capacity']} mA",
         608,16,536,46,21,TEAL,True,RIGHT)
    g.node(p,"panel",25,83,155,83,"点击网络追线",TEAL)
    stride=955/len(d["modules"])
    mid=lambda j:193+stride*(j+.5)
    for i,m in enumerate(d["modules"]):
        key=f"u{i+1}"
        x=mid(i)-stride/2+5
        src=any(pin[2]=="source" for pin in m["pins"])
        g.node(p,key,x,83,stride-10,83,("供电 " if src else "负载 ")+f"{m['ma']} mA",
               AMBER if src else BLUE)
        rect(p,x,178,stride-10,484,"#dceeea" if g.module==key else "#edf3f1",13)
    height=min(102,480/len(ports))
    top=178+(484-height*len(ports))/2
    holes={w["src"]:g.m.display(w["dst"],g.v) for w in g.m.lines}
    for i,(net,contacts) in enumerate(ports.items()):
        y=top+(i+.5)*height
        c=color(net)
        hi=g.net==net or g.hover==("net",net)
        end=mid(max(t[0] for t in contacts))
        g.cable(p,net,[(156,y),(end,y)],col=c,wide=4 if hi else 2.8)
        box=rect(p,26,y-19,133,38,c if hi else WHITE,9,c,1.8)
        text(p,net,31,y-18,123,36,22,WHITE if hi else c,True,mono=True)
        g.hit(box,"net",net," · ".join(end for _,end,_ in contacts))
        for ix,endpoint,mode in contacts:
            x=mid(ix);pin=endpoint.split(":")[1]
            width=min(205,stride-35)
            h=min(70,height-6)
            box=rect(p,x-width/2,y-h/2,width,h,c if hi else WHITE,10,c,1.8)
            text(p,pin,x-width/2+3,y-h/2+1,width-6,h*.54,22 if h>45 else 17,WHITE if hi else INK,True,mono=True)
            text(p,MODES[mode]+"   "+holes[endpoint],x-width/2+3,y,width-6,h*.46,16 if h>45 else 13,WHITE if hi else MUTE,True)
            g.hit(box,"net",net,g.m.display(endpoint,g.v)+"  →  "+holes[endpoint]+"\n"+MODES[mode])
    text(p,"一行对应一个网络    ·    同行端子相连    ·    只有标出引脚的模块接入",32,673,1115,39,19,MUTE,True)


def carrier_exterior(g,p,d):
    """Row and column placement comes from the very same holes checked by Model."""
    from .harness import projection,limits
    draw_grid(p,g.cw,g.ch)
    bb=g.v=="bb";detail=g.angle=="detail"
    groups=projection(d);info=limits(d)
    text(p,"模块转接   /   "+TYPES[g.v]+("  ·  孔位" if detail else "  ·  全貌"),37,16,686,53,30,INK,True,LEFT)
    text(p,"信号线独立落点   ·   图为元件面",728,16,432,53,19,MUTE,True,RIGHT)
    fg=INK if bb else "#ebfff3"
    muted=MUTE if bb else "#ccece0"
    start=174 if detail else 352
    width=1161-start
    rect(p,start+4,98,width,567,"#b8cdc7",23)
    rect(p,start,90,width,567,WHITE if bb else "#11594e",23,"#c2d5d0" if bb else "#0d423a",2)
    if g.selected=="panel" or g.hover==("mod","panel"):rect(p,start-4,86,width+8,575,None,24,TEAL,4)
    g.hit(QRectF(start,90,width,567),"mod","panel","无源转接 · 各列相互隔离")
    n=len(groups)
    xstep=(width-86)/n
    xc=lambda i:start+43+(i+.5)*xstep
    yc=lambda i:232+80*i
    for i,(net,ends) in enumerate(groups.items()):
        x=xc(i);c=color(net)
        rect(p,x-xstep*.45,117,xstep*.9,43,WHITE,8,c,1.5)
        text(p,net,x-xstep*.44,119,xstep*.88,39,21,c,True,mono=True)
        text(p,str(3+2*i) if bb else "J"+str(i+1),x-xstep*.44,162,xstep*.88,31,18,fg,True,mono=True)
        if bb:
            rect(p,x-xstep*.44,195,xstep*.88,402,"#eff5f3",8)
            for r in range(5):
                y=yc(r)
                for dx in (-.5,0,.5):
                    px=x+xstep*dx
                    rect(p,px-6,y-6,12,12,"#b0c4c0",2)
                    rect(p,px-4,y-4,8,8,"#3d504f",1)
        else:
            line(p,[(x,yc(ends[0][0])),(x,yc(ends[-1][0]))],"#77c49c",7)
        for order,(r,end,mode) in enumerate(ends):
            y=yc(r);pin=end.split(":")[-1]
            selected=g.selected=="u"+str(r+1)
            box=rect(p,x-xstep*.39,y-32,xstep*.78,64,"#e7fff5" if selected else WHITE,9,
                     TEAL if selected else "#ccdcd7",3 if selected else 1)
            disc(p,x,y,7,"#e9c36f",c,2);disc(p,x,y,3,BLACK)
            if g.show_names:
                text(p,pin,x-xstep*.38,y-31,xstep*.76,22,18,INK,True,mono=True)
                t=("ABCDE"[r]+str(3+2*i)) if bb else f"J{i+1}.{order+1}"
                text(p,t,x-xstep*.38,y+7,xstep*.76,23,17,c,True,mono=True)
            g.hit(box,"mod",f"u{r+1}",g.model.display(end,g.v)+" · "+net)
    for i,m in enumerate(d["modules"]):
        key=f"u{i+1}"
        y=yc(i)
        active=g.selected==key or g.hover==("mod",key)
        theme=(TEAL if active else "#215479" if i==0 else "#234944")
        text(p,"ABCDE"[i] if bb else f"U{i+1}",start+2,y-15,40,29,18,fg,True,mono=True)
        line(p,[(start-44,y),(start-8,y)],TEAL if active else MUTE,4)
        disc(p,start-4,y,5,TEAL)
        box=rect(p,35,y-35,start-66,70,theme,12,AMBER if active else theme,2)
        if detail:
            text(p,f"U{i+1}",38,y-29,start-72,56,24,WHITE,True,mono=True)
        else:
            rect(p,48,y-20,41,40,"#172833",5,"#abbec1",1)
            for j in range(5):
                for x in (45,92):line(p,[(x-3,y-14+7*j),(x+3,y-14+7*j)],"#c0d7da",2)
            for j in range(4):disc(p,start-45,y-19+13*j,3.6,"#ffcf75")
            text(p,f"U{i+1} · "+m["name"],103,y-30,start-163,31,22,WHITE,True,LEFT)
            text(p,m["model"][:17],103,y,start-163,29,16,"#cef0e4",False,LEFT)
        g.hit(box,"mod",key,m["model"]+"\n"+m["role"])
    text(p,"A–E 每列互通，其他孔留空" if bb else "独立焊线端子，按网络列相连",start+25,601,width-50,38,19,muted,True)
    text(p,f"标称 {info['mv']/1000:g} V     /     {n} 组网络     /     "+str(len(g.model.lines))+" 根引线",
         40,675,1117,51,24,TEAL,True)
    text(p,"按行找模块，按列找网络    ·    本图不表示模块实物脚序    ·    断电核对丝印及方向",32,733,1130,35,19,MUTE,False)
