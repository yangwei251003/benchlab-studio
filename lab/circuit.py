"""Derive both physical builds, catalogue, and budget from a validated circuit."""
from __future__ import annotations

from collections import defaultdict
import csv
import io
from urllib.parse import quote
from .spec import COLORS, validate

ST_URL = "https://www.st.com/en/microcontrollers-microprocessors/stm32f103c8.html"
STLINK_URL = "https://www.st.com/en/development-tools/st-link-v2.html"


def buy(query):
    return "https://s.taobao.com/search?q=" + quote(query)


class Circuit:
    def __init__(self, spec):
        self.spec = validate(spec)
        self.board = {"size": [], "parts": {}, "tracks": [], "silk": []}
        self.assembly = {"version": 2, "kind": "generic", "cols": 30, "modules": {}, "pads": {}, "leads": []}
        self.prices = []
        self.groups = defaultdict(list)
        self.pins = {}
        self.modules = self.assembly["modules"]
        self.module("panel","信号板","面包板 / 单面直插 PCB","板上 A–E 同列相通，PCB 以焊盘序号为准。",
                    "固定被动器件并按网络分配电源和信号。","断电用通断档核对同名网络，排除相邻网络短接。")
        if self.spec["type"]=="controller":
            self.controller()
        elif self.spec["type"]=="harness":
            from .harness import populate
            populate(self)
        elif self.spec["type"]=="divider":
            self.divider()
        else:
            self.filter()
        self.route()
        columns = self.assembly["cols"]
        self.part("bread","面包板",("400 孔 · 30 列" if columns==30 else "830 孔 · 63 列"),
                  1,5 if columns==30 else 9,15 if columns==30 else 24,"bb","确认同列孔是否相通，两侧电源轨留空。")
        self.part("pcb","PCB 打样","单面布线 FR-4 · 通孔原型",1,8,35,"pcb",
                  "先核对实物孔距、孔径、焊盘极性与板厂规则。未完成 DRC。","https://www.jlc.com/")
        self.part("wire","跳线与焊材","杜邦线 公母 / 单芯线",1,4,12,"both","PCB 版外接线可焊接单排针或使用线束并做固定。")
        self.part("shipping","运费预留","合并发货预留",1,0,12,"both","估算，不含万用表、电烙铁等通用工具。","")

    def module(self,key,label,title,pins,role,check,url=""):
        self.modules[key]=dict(label=label,title=title,pins=pins,role=role,check=check,url=url)

    def part(self,code,item,spec,qty,lo,hi,scope="both",note="",url=None):
        self.prices.append(dict(code=code,item=item,spec=spec,qty=qty,lo=lo,hi=hi,scope=scope,
            note=note or "核对规格、方向与实物尺寸。",source="教学估算",owned=False,
            url=buy(item+" "+spec) if url is None else url))

    def link(self,net,src,dst,tip,group="信号",scope="both",op="接线",via=None,other=None):
        lead=dict(group=group,net=net,src=src,dst=dst,tip=tip,scope=scope,op=op)
        if via:lead.update(via=via,other=other)
        self.assembly["leads"].append(lead)
        for end,key in [(src,net),(dst,other or net)]:
            if end.startswith("host:"):
                self.pins[end[5:]]=key

    def footprint(self,ref,title,pads,mark=""):
        data=[title]
        self.board["parts"][ref]=data
        for i,(hole,net) in enumerate(pads,1):
            if hole in self.assembly["pads"]:raise ValueError("重复占孔 "+hole)
            self.assembly["pads"][hole]=f"{ref}.{i}"
            x=round(4+(int(hole[1:])-1)*2.54,2)
            y=round(6+"ABCDE".index(hole[0])*3.81,2)
            data.append([net,x,y,1])
            self.groups[net].append((x,y))
        x,y=data[1][1:3]
        self.board["silk"].append([mark or ref,round(x-1,2),round(y-2.1,2)])

    def port(self,ref,hole,net,end,desc,group="信号",mark=""):
        self.footprint(ref,net,[(hole,net)],mark or ref)
        self.link(net,end,"@"+hole,desc,group)

    def mounted(self,key,ref,title,h1,h2,n1,n2,tip,op="安装",mark=""):
        self.footprint(ref,title,[(h1,n1),(h2,n2)],mark)
        self.link(n1,"@"+h1,"@"+h2,tip,"板上器件",op=op,via=key,other=n2)

    def route(self):
        # The only shared bus runs below all pads. Each other net occupies one strip.
        xmax=0
        for net,points in self.groups.items():
            cols=defaultdict(list)
            for x,y in points:
                cols[x].append(y)
                xmax=max(xmax,x)
            xs=sorted(cols)
            if len(xs)>1:
                if net!="GND":raise ValueError("不同信号列需要额外跳线")
                self.board["tracks"].append([net,[xs[0],26],[xs[-1],26]])
            for x,ys in cols.items():
                if len(xs)>1:ys.append(26)
                if min(ys)<max(ys):self.board["tracks"].append([net,[x,min(ys)],[x,max(ys)]])
        self.board["size"]=[round(xmax+7,2),30]
        if xmax>78:self.assembly["cols"]=63

    def filter(self):
        r,nf=self.spec["r"],self.spec["nf"]
        self.module("source","信号源","限流信号源","OUT、GND，0–3.3 V 单极性阶跃",
            "向电路施加低压阶跃，不接市电。","先空载确认幅值、直流偏置、参考地。")
        self.module("scope","测量","高阻示波器","CH1、GND。默认 10× 探头，匹配示波器倍率。",
            "在输出端观测电容充电曲线。","共地，确认地夹只连电路公共地。")
        self.module("r1","R1",f"串联电阻 · {r} Ω","无极性，轴向 10.16 mm","与 C1 决定充电速度。","断电确认阻值。")
        self.module("c1","C1",f"非极性电容 · {nf} nF","引脚间距 2.54 mm，额定 ≥ 10 V","对高频信号提供低阻通路。","核对容量、介质和引脚间距。")
        self.port("J1","A8","GND","source:GND","信号源公共地。","供电")
        self.port("J2","B8","GND","scope:GND","示波器地只接 GND。","供电")
        self.port("J3","A3","IN","source:OUT","串联电阻之前，检查单极性阶跃幅值。")
        self.port("J4","A7","OUT","scope:CH1","高阻探头尖端接输出。")
        self.mounted("r1","R1",str(r)+" ohm","B3","B7","IN","OUT","串联，跨四个 2.54 mm 孔距。","装电阻")
        self.mounted("c1","C1",str(nf)+" nF","D7","D8","OUT","GND","选非极性电容，跨输出和地。","装电容")
        self.part("r1","金属膜电阻",f"{r} Ω 1% 1/4 W",1,.05,.5)
        self.part("c1","非极性电容",f"{nf} nF 10 V 直插",1,.15,2,note="按实物核对 2.54 mm 脚距。")
        self.part("instruments","测量设备","实验室借用信号源和示波器",1,0,0,
                  note="假定可借用。自行购买或租用另计，软件仿真无需实物。",url="")

    def divider(self):
        d=self.spec
        self.module("source","直流源","限流低压直流源",f"OUT、GND，设置 {d['mv']/1000:g} V。",
            "为电阻网络提供直流输入。","先核对极性、限流设置与空载电压。")
        self.module("scope","电压表","高内阻数字万用表","黑表笔接 COM，红表笔接 V，选直流电压档。",
            "测量分压中点对地电压。","确认表笔不在电流插孔，核对量程及仪表输入电阻。")
        self.port("J1","A11","GND","source:GND","断电准备公共参考地。","供电")
        self.port("J2","B11","GND","scope:COM","黑表笔连接公共地。","供电")
        self.port("J3","A3","IN","source:OUT","限流直流源正端，所有线路复核后才开启输出。")
        self.port("J4","A7","OUT","scope:V","红表笔接分压点，使用直流电压档。")
        for i,(key,a,b,high,low,what) in enumerate([
            ("top","B3","B7","IN","OUT","上臂 · 限制来自输入的电流。"),
            ("bottom","C7","C11","OUT","GND","下臂 · 与上臂共同设定输出比例。"),
            ("load","E7","E11","OUT","GND","负载 · 与下臂并联，降低分压输出。")],1):
            if d[key]==0:continue
            tag=f"R{i}"
            code=tag.lower()
            value=d[key]
            self.module(code,tag,f"{tag} · {value} Ω","无极性，轴向 10.16 mm。",what,"断电测量各独立电阻，核对阻值。")
            self.mounted(code,tag,str(value)+" ohm",a,b,high,low,what,"装电阻")
            self.part(code,tag+" 金属膜电阻",f"{value} Ω 1% 1/4 W",1,.05,.5)
        self.part("instruments","测量设备","借用限流电源和高阻万用表",1,0,0,note="未计仪表购置费。仿真不需要仪表。",url="")

    def controller(self):
        inp=self.spec["input"]
        mode,pin=inp["kind"],inp["pin"]
        outs=self.spec["outputs"]
        grounds=[1]
        self.module("host","主控","STM32F103C8 / CB 最小系统板","3.3 V 逻辑，8 MHz HSI。"+"、".join(
                    [s["pin"] for s in outs]+([pin] if pin else [])),
                    "执行状态机，每 10 ms 采样与更新。","断开外设，先量 3V3 对 GND 的电压并核对 SWD。",ST_URL)
        self.module("power","USB 电源","带限流的 5 V USB 电源","只接已确认含稳压器的主控 USB 接口。",
                    "主控板稳压到 3.3 V。","禁止多路并供，杜绝把 5 V 直接送入 3V3 或信号脚。")
        self.module("link","ST-Link","ST-Link / SWD 下载接口","SWDIO、SWCLK、GND。仅确认 VTref 为输入时接参考电压。",
                    "写入及读回运行心跳。","按实际探针针脚表核对，不把标注为 3.3 V 输出的脚接上。",STLINK_URL)
        self.part("host","STM32F103C8T6","最小系统板 3.3 V 带稳压",1,10,28,note="核实是真实 F103C8 或 CB 型及板载稳压。")
        self.part("power","USB 供电","限流 5 V 电源与匹配 USB 线",1,8,24)
        self.part("link","ST-Link","SWD 探针及连接线",1,15,65,note="预算占位，原厂价格可能超出。核对参考电压方向。")
        self.port("J1","A1","GND","host:GND","先做公共地，所有 LED 共用此地。","供电")
        if mode in ("light","pot"):
            self.port("J2","A2","3V3","host:3V3","取板上 3.3 V，禁止接到 5 V。","供电")
        if mode!="none":
            key="KEY" if mode=="button" else "SENSE"
            self.port("J3","A3",key,"host:"+pin,("内部上拉，按下变低。" if key=="KEY" else "只允许 0–3.3 V。"))
        if mode=="button":
            self.module("key","SW1","常开瞬时开关","COM 接 GND，NO 接 "+pin,"闭合时请求切换状态。","用通断档确认松手断开、按下导通。")
            self.port("J4","C1","GND","key:COM","常开按钮公共端，不接电源正端。")
            self.port("J5","C3","KEY","key:NO","开关另一端，使用独立引线。")
            self.part("key","常开瞬时按键","干接点 两线引出",1,.5,4)
        if mode=="pot":
            self.module("pot","RV1","10 kΩ 线性电位器","外侧两端接 3V3 和地，滑臂接 "+pin,
                        "手动模拟传感器电压。","断电用电阻档确定滑臂，缓慢旋转观察输入。")
            for ref,hole,net,leg in (("J4","C1","GND","低端"),("J5","C2","3V3","高端"),("J6","C3","SENSE","滑臂")):
                self.port(ref,hole,net,"pot:"+leg,"线束接出，确认端子顺序。")
            self.part("pot","线性电位器","B10K 三线引出",1,1,5)
        if mode=="light":
            self.module("light","光敏","光敏电阻上臂","3V3 至 SENSE，无极性。","亮时阻值下降，分压点升高。","遮挡时 ADC 码应下降，阈值须按房间亮度标定。")
            self.module("bias","R6","10 kΩ 下拉电阻","SENSE 至 GND，无极性。","构成光敏分压下臂。","断电检查阻值，避免悬空。")
            self.mounted("light","R7","LDR","E2","E3","3V3","SENSE","感光面向外，引脚间距 2.54 mm。","装光敏")
            self.mounted("bias","R6","10k","C3","C7","SENSE","GND","分压下臂，跨四个孔距。","装电阻")
            self.part("light","光敏电阻","GL5528 类 直插",1,.4,2,note="实测明暗阻值与脚距，按环境标定。")
            self.part("bias","金属膜电阻","10 kΩ 1% 1/4 W",1,.05,.5)
            grounds.append(7)
        for i,out in enumerate(outs,1):
            x=8+(i-1)*7
            n,anode,key=f"OUT{i}",f"A{i}_LED",f"led{i}"
            col=COLORS[out["color"]][0]
            self.module("r"+str(i),f"R{i}","1 kΩ 串联限流",f"{out['pin']} 经 R{i} 接 D{i} 正极。","限制该路 LED 电流，每路独立。","断电逐路测阻，禁止用跳线短接。")
            self.module(key,f"D{i} {col}",out["label"]+" · "+col+"灯","A 正极接电阻，K 负极接地。","亮起表示"+out["label"]+"。","按器件资料与二极管档核对极性，选低压降高亮 LED。")
            self.port("J"+str(10+i),"A"+str(x),n,"host:"+out["pin"],f"只驱动 R{i} 和 D{i}，不直接接灯。")
            self.mounted("r"+str(i),f"R{i}","1k",f"B{x}",f"B{x+4}",n,anode,"轴向电阻 10.16 mm，独立串联。","装电阻")
            self.mounted(key,f"D{i}",out["color"],f"D{x+4}",f"D{x+5}",anode,"GND",f"D{i} 先接正极 A，再接负极 K 到地。","装 LED",f"D{i}+")
            grounds.append(x+5)
        self.part("limit","金属膜电阻","1 kΩ 1% 1/4 W",len(outs),.05,.5)
        for col,(name,_) in COLORS.items():
            count=sum(o["color"]==col for o in outs)
            if count:self.part(col,"直插 LED",name+"色 3 mm 低压降",count,.1,1,note="高亮型，工作电流约 1 mA，核对颜色和极性。")
        for i,(a,b) in enumerate(zip(grounds,grounds[1:])):
            row="B" if i%2==0 else "E"
            self.link("GND",f"@{row}{a}",f"@{row}{b}","面包板跨列地线，PCB 上由铜线代替。","公共地","bb","跳线")
        for pad,net,tip in (("GND","GND","共参考地。"),("PA13","SWDIO","调试数据。"),("PA14","SWCLK","调试时钟。"),
                            ("3V3","3V3","仅在确认 VTref 为电压检测输入时连接，输出型 3V3 脚悬空。")):
            dst="VTref 输入" if pad=="3V3" else net
            self.link(net,"host:"+pad,"link:"+dst,tip,"调试",op="按需" if pad=="3V3" else "下载")
        self.link("USB","power:USB","host:USB","前面全部断电复核后，最后接限流 USB。不得并接探针电源。","供电",op="最后供电")

    def csv(self):
        buffer=io.StringIO(newline="")
        writer=csv.writer(buffer,lineterminator="\n")
        writer.writerow(["名称","规格","数量","渠道","链接","备注"])
        for r in self.prices:
            writer.writerow([r["item"],r["spec"],r["qty"],"询价" if r["url"] else "预算预留",r["url"],r["scope"]+" · "+r["note"]])
        return buffer.getvalue()
