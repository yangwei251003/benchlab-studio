"""Passive low-voltage fan-out boards for user-defined modules and pin lists."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from itertools import combinations
import re

MODES={"gnd":"公共地","source":"供电端","load":"受电端","out":"推挽输出","in":"信号输入","bus":"开漏总线"}
LEVELS=(1800,2500,3000,3300,5000)
GUIDE="""转接板 type 为 harness，version 为 1，modules 含 2–5 个模块。模块字段 name（短名）、model（型号）、role（作用）、mv（接口毫伏）、ma（供电可用或负载需求毫安）、lo 和 hi（人民币单价范围）、pins（引脚数组）。
每个引脚为 [实际脚名,网络名,方向]。每块有一个 GND/gnd 和一个 VCC/source 或 VCC/load。只允许一个电源。其余网络名用大写字母、数字和下划线，同一网络只接一个 out 和若干 in，或全部为 bus 开漏。2–10 组网络，每个模块在每个网络只接一个引脚。仅同一标称电平 1800、2500、3000、3300 或 5000 mV，声明的总负载和板上可用电流不超过 100 mA。只设计无源转接板，不生成模块固件或模拟器件内部协议。"""


def sample(display=True):
    modules=[
        dict(name="主控",model="STM32F103C8T6 核心板",role="提供已核对的低压逻辑电源，PB6 与 PB7 作为 I²C 接口。",mv=3300,ma=60,lo=12,hi=32,
             pins=[["GND","GND","gnd"],["3V3","VCC","source"],["PB6","SCL","bus"],["PB7","SDA","bus"]]),
        dict(name="温湿度",model="SHT31-DIS 3.3V 模块",role="温湿度传感器。接收总线时钟，双向传递数据。",mv=3300,ma=8,lo=9,hi=32,
             pins=[["GND","GND","gnd"],["VDD","VCC","load"],["SCL","SCL","bus"],["SDA","SDA","bus"]])]
    if display:
        modules.append(dict(name="显示",model="SSD1306 3.3V I2C 模块",role="预留测量结果显示接口。需另行实现显示驱动。",mv=3300,ma=30,lo=8,hi=24,
                pins=[["GND","GND","gnd"],["VCC","VCC","load"],["SCL","SCL","bus"],["SDA","SDA","bus"]]))
    return dict(version=1,type="harness",modules=modules)


def projection(spec):
    groups=defaultdict(list)
    for index,module in enumerate(spec["modules"]):
        key=f"u{index+1}"
        for pin,net,mode in module["pins"]:
            groups[net].append((index,key+":"+pin,mode))
    return {key:groups[key] for key in ("GND","VCC",*sorted(set(groups)-{"VCC","GND"}))}


def limits(spec):
    capacity=demand=0
    for m in spec["modules"]:
        if any(x[2]=="source" for x in m["pins"]):capacity=m["ma"]
        else:demand+=m["ma"]
    return dict(mv=spec["modules"][0]["mv"],capacity=capacity,demand=demand)


def validate_harness(d):
    if set(d)!={"version","type","modules"} or not isinstance(d["modules"],list) or not 2<=len(d["modules"])<=5:
        raise ValueError("转接板需要 2–5 个独立模块。")
    from .spec import _fields,_integer
    names=set()
    for i,m in enumerate(d["modules"],1):
        _fields(m,"name model role mv ma lo hi pins",f"模块 {i}")
        for k,n in (("name",8),("model",48),("role",120)):
            v=m[k]
            if not isinstance(v,str) or not 1<=len(v)<=n or v.strip()!=v or not re.match(r'^\w',v) or re.search(r'[\x00-\x1f<>|`]',v):
                raise ValueError(f"模块 {i} 的 {k} 需要以文字开头的 1–{n} 字单行说明。")
        if m["name"].casefold() in names:raise ValueError(f"模块 {i} 短名重复，请区分同型号器件。")
        names.add(m["name"].casefold())
        if type(m["mv"]) is not int or m["mv"] not in LEVELS or m["mv"]!=d["modules"][0]["mv"]:
            raise ValueError(f"模块 {i} 接口电压不匹配。只支持同一电平的低压直连，请分开设计转换电路。")
        _integer(m["ma"],1,100,f"模块 {i} 声明电流 / mA")
        if any(type(m[k]) not in (int,float) or not 0<=m[k]<=9999 or round(m[k],2)!=m[k] for k in ("lo","hi")) or m["lo"]>m["hi"]:
            raise ValueError(f"模块 {i} 的单价范围无效，最多保留两位小数。")
        if not isinstance(m["pins"],list) or not 2<=len(m["pins"])<=10:raise ValueError(f"模块 {i} 需要 2–10 个引脚。")
        seen=set();wired=set()
        for j,row in enumerate(m["pins"],1):
            if not isinstance(row,list) or len(row)!=3 or not all(isinstance(s,str) for s in row):
                raise ValueError(f"模块 {i} 第 {j} 项需要 [引脚, 网络, 方向]。")
            pin,net,mode=row
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_+-]{0,8}",pin) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,7}",net):
                raise ValueError(f"模块 {i} 第 {j} 项脚名限 9 位，网络名限 8 位大写英文、数字和下划线。")
            if pin.upper() in seen or net in wired:raise ValueError(f"{m['name']} 重复引脚或网络 {pin} / {net}。")
            seen.add(pin.upper());wired.add(net)
            allowed={"GND":{"gnd"},"VCC":{"source","load"}}.get(net,{"in","out","bus"})
            if mode not in allowed:raise ValueError(f"{m['name']} 的 {pin} 方向与 {net} 不符。")
            if pin.upper() in ("GND","VSS","AGND","DGND") and net!="GND":
                raise ValueError(f"接地引脚 {pin} 必须接 GND。")
            if pin.upper() in ("3V3","5V","VDD","VCC","1V8") and net!="VCC":
                raise ValueError(f"电源引脚 {pin} 必须接 VCC。")
            if {"3V3":3300,"1V8":1800,"5V":5000}.get(pin.upper(),m["mv"])!=m["mv"]:
                raise ValueError(f"{pin} 与声明电压不符。")
        if not {"GND","VCC"}.issubset(wired):raise ValueError(f"{m['name']} 缺少 GND 或 VCC。")
    groups=projection(d)
    if not 2<=len(groups)<=10:raise ValueError("只支持 2–10 个独立网络。请把复杂系统拆成子板。")
    if sum(k=="source" for _,_,k in groups["VCC"])!=1:raise ValueError("VCC 必须只有一个供电端，禁止并联电源输出。")
    cap=limits(d)
    if cap["demand"]>cap["capacity"]:raise ValueError(f"电流预算不足。负载 {cap['demand']} mA，可用 {cap['capacity']} mA。")
    for net,contacts in groups.items():
        if len(contacts)<2:raise ValueError(f"{net} 只有一个端点，请补齐连接。")
        if net not in ("GND","VCC"):
            roles=[r for _,_,r in contacts]
            if not (set(roles)=={"bus"} or (roles.count("out")==1 and roles.count("in")==len(roles)-1)):
                raise ValueError(f"{net} 方向冲突。请保留一个推挽输出和若干输入，或全线使用开漏总线。")
    return deepcopy(d)


def populate(c):
    d=c.spec
    groups=projection(d)
    c.module("panel","转接板","无源低压转接板","同名网络沿一列相通，各列相互隔离。",
             "为外部模块分配独立引线端子。","只在断电且所有模块均拔下时测通断。")
    for i,m in enumerate(d["modules"],1):
        key=f"u{i}"
        label=f"U{i} · "+m["name"]
        source=any(r[2]=="source" for r in m["pins"])
        desc=("可提供" if source else "需预留")+f" {m['ma']} mA"
        c.module(key,label,m["model"],"   ".join(pin+" → "+net+" "+MODES[role] for pin,net,role in m["pins"]),
                 m["role"],f"按 {m['mv']/1000:g} V，{desc} 设计。核实真实接口顺序、峰值电流和板载上下拉。")
        c.part(key,m["name"],m["model"],1,m["lo"],m["hi"],note=f"{label}。{desc}。以实际模块数据手册为准。")
    for ix,(net,contacts) in enumerate(groups.items(),1):
        pads=[]
        for row,end,mode in contacts:
            hole="ABCDE"[row]+str(2*ix+1)
            pads.append((hole,net))
            tip={"gnd":"先核对地线，不能用机壳替代。","source":"唯一供电端。全程断电接线，最后核对供电方向。",
                 "load":"受电引脚，核实额定电压和极性。","bus":"开漏总线。核对上拉电压、并联等效阻值和地址。",
                 "out":"仅接收端可以与此推挽输出相连。","in":"核对输入阈值、上电状态和参考地。"}[mode]
            c.link(net,end,"@"+hole,tip,"电源与地" if net in ("VCC","GND") else MODES[mode])
            c.pins[end]=net
        c.footprint(f"J{ix}","独立引线 "+net,pads,f"J{ix}")


def verify(spec,model):
    """Compare ideal point-to-point connectivity, then interrupt each contact and bridge every pair of nets."""
    groups=projection(spec)
    expected={end:key for key,contacts in groups.items() for _,end,_ in contacts}
    points=sorted(expected)
    pairs=list(combinations(points,2))
    def matrix(mapping):
        return {p for p in pairs if mapping[p[0]]==mapping[p[1]]}
    nominal=matrix(expected)
    for v in ("bb","pcb"):
        if model.relation[v][1]!=expected:raise ValueError("转接板外部端点与设计定义不符。")
        actual={}
        for line_id in model.active(v):
            line=model.lines[line_id];hole=line["dst"].removeprefix("@")
            group=model._strip(hole) if v=="bb" else model.pin_info[model.pads[hole]][0]
            actual[line["src"]]=group
        if matrix(actual)!=nominal:raise ValueError("转接板导通矩阵不匹配。")
    tests=[]
    for end in points:
        actual=expected.copy();actual[end]=None
        changed=len(matrix(actual)^nominal)
        tests.append(["断线",end,changed])
    for a,b in combinations(groups,2):
        actual={e:(a if n==b else n) for e,n in expected.items()}
        tests.append(["短接",a+" / "+b,len(matrix(actual)^nominal)])
    if not all(row[-1] for row in tests):raise ValueError("存在无法区分的单点故障，需补充测试点。")
    return dict(kind="harness",columns=["fault","location","changed_pairs"],faults=tests,connections=expected,
                nets=len(groups),pairs=len(pairs),connected=len(nominal),**limits(spec),
                cases=["双版全端点通断矩阵","逐端断线","任意两网短接","方向与标称供电预算"])
