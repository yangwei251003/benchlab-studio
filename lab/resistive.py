"""One ideal DC voltage source and a user-defined passive resistor network.

Only bounded numeric data is interpreted. Exact nodal equations keep a balanced
bridge at zero current without thresholds or rounding tiny differences away.
"""
from __future__ import annotations

from fractions import Fraction
import re

BRIDGE="""电阻网络 5 V
R1 VCC A 1 kΩ
R2 A GND 2 kΩ
R3 VCC B 2 kΩ
R4 B GND 1 kΩ
R5 A B 1 kΩ"""
NODE=r"(?:VCC|GND|[A-Z][A-Z0-9]{0,4})"
NUMBER=r"(?:[0-9]{1,9}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})"
PART=re.compile(rf"(R[1-9][0-9]{{0,2}})\s+({NODE})\s+({NODE})\s+({NUMBER})\s*([kK千M兆]?)(Ω|Ω|欧姆|欧|(?i:ohms?))?")
SCALE={"":1,"k":1000,"K":1000,"千":1000,"M":1000000,"兆":1000000}
USAGE="首行写「电阻网络 5 V」，之后每行写「R1 VCC A 1 kΩ」这样的电阻，电源节点用 VCC 和 GND。"
ZERO=Fraction(0)


def parse(question):
    """Receive a compact table or a flat series/parallel question with explicit units."""
    head,*tail=re.split(r"[\n;；]+",question.strip())
    kind="直流电阻网络"
    if re.match(r"^(?:直流)?电阻网络",head):
        match=re.fullmatch(rf"(?:直流)?电阻网络[\s:：]*(?:电源\s*)?({NUMBER})\s*[Vv伏]",head.strip())
        if not match:raise ValueError(USAGE)
        voltage=Fraction(match[1])
        parts=[]
        for i,row in enumerate(tail,2):
            if not row.strip():continue
            # Keep the original prefix case. Lowercase m means milli and is not accepted as mega.
            raw=PART.fullmatch(row.strip())
            if not raw:
                columns=row.split(maxsplit=3)
                if len(columns)==4:
                    raw=PART.fullmatch(" ".join(k.upper() for k in columns[:3])+" "+columns[3])
            if not raw or (not raw[5] and not raw[6]):
                raise ValueError(f"第 {i} 行无法识别。"+USAGE)
            parts.append((raw[1],raw[2],raw[3],Fraction(raw[4])*SCALE[raw[5]]))
        return voltage,parts,kind,False
    if not re.search(r"并联|串联",question):return None
    if re.search(r"LED|二极管|分压|负载|灯|电感|电容|电池|电源串联|电源并联|串并联|混联|电桥|内阻|偏差|容差|线圈|电机|交流|电抗|RLC|频率|[a-z]F\b",question,re.I):
        return None
    series="串联" in question
    if series and "并联" in question:return None
    from .lesson import quantities,UNIT
    # Reject unitless extra values, ranges, and ambiguous repetition.
    numeric=re.sub(r"(\d)\s*([kK])(?=\s*(?:[,，。、+；\s？?]|$|和|与|并联|串联|电阻))",r"\1\2Ω",question)
    voltage,values,current,caps=quantities(numeric)
    if current or caps or not values or len(voltage)>1:return None
    if re.search(r"(?:\d|\.)[eE][+\-]?\d|(?:\d|\.)(?:\s*[-~到至–]\s*)\d|[±~≈]\s*\d",question):return None
    rest=UNIT.sub(" ",numeric)
    rest=re.sub(r"\b[Rr][1-9]\d?\s*[=＝:：]"," ",rest)
    count=re.search(r"(两|二|三|四|五|六|七|八|九|十|[0-9]{1,2})\s*(?:个|只|颗|支)",rest)
    if count:
        word=count[1]
        n=int(word) if word.isdigit() else "零一二三四五六七八九十".find(word.replace("两","二"))
        if not 2<=n<=12:raise ValueError("一次可核算 2–12 个电阻。")
        if len(values)==1:values*=n
        elif len(values)!=n:raise ValueError("电阻数量与给出的阻值不一致，请逐个写明。")
        rest=rest[:count.start()]+rest[count.end():]
    if re.search(r"\d|另外|再接|先串|先并|电阻率|开关|有源|断路|短路|未知|求.*阻值.*使",rest):
        return None
    if len(values)<2:return None
    src=Fraction(str(voltage[0])) if voltage else Fraction(1)
    tags=["VCC"]+["N"+str(i) for i in range(1,len(values))]+["GND"]
    parts=[(f"R{i+1}",tags[i] if series else "VCC",tags[i+1] if series else "GND",Fraction(str(r)))
           for i,r in enumerate(values)]
    return src,parts,"电阻串联" if series else "电阻并联",not voltage


def exact_network(voltage,parts):
    if not Fraction(1,10)<=voltage<=24:raise ValueError("教学模型电压范围为 0.1 至 24 V。")
    if not 2<=len(parts)<=12:raise ValueError("一次可核算 2–12 个电阻。")
    graph={}
    seen=set()
    for name,a,b,resistance in parts:
        if name in seen:raise ValueError(name+" 编号重复，请给每个支路独立编号。")
        seen.add(name)
        if a==b:raise ValueError(name+" 两端是同一节点，请检查端点。")
        if not 1<=resistance<=100000000:raise ValueError(name+" 请使用 1 Ω 至 100 MΩ 的正电阻。")
        for u,v in ((a,b),(b,a)):graph.setdefault(u,set()).add(v)
    if not {"VCC","GND"}<=graph.keys():raise ValueError("网络须同时接入 VCC 和 GND。")
    reached={"VCC"}
    while True:
        more=set().union(*(graph[v] for v in reached))-reached
        if not more:break
        reached.update(more)
    if graph.keys()-reached:
        raise ValueError("存在与电源隔离的节点 "+"、".join(sorted(graph.keys()-reached))+"，请检查连接。")
    known={"VCC":voltage,"GND":ZERO}
    names=[v for v in graph if v not in known]
    n=len(names)
    matrix=[[ZERO]*(n+1) for _ in names]
    for _,a,b,r in parts:
        g=Fraction(1)/r
        for u,v in ((a,b),(b,a)):
            if u in known:continue
            i=names.index(u)
            matrix[i][i]+=g
            if v in known:matrix[i][-1]+=g*known[v]
            else:matrix[i][names.index(v)]-=g
    for i in range(n):
        # The conductance matrix for a connected passive network is positive definite.
        pivot=matrix[i][i]
        if not pivot:raise ValueError("节点方程不唯一，请检查共地与悬空支路。")
        matrix[i]=[e/pivot for e in matrix[i]]
        for j in range(n):
            if j!=i and matrix[j][i]:
                g=matrix[j][i]
                matrix[j]=[a-g*b for a,b in zip(matrix[j],matrix[i])]
    known.update({name:matrix[i][-1] for i,name in enumerate(names)})
    currents=dict.fromkeys(graph,ZERO)
    rows=[]
    power=ZERO
    for name,a,b,r in parts:
        drop=known[a]-known[b]
        current=drop/r
        p=current*drop
        power+=p
        currents[a]+=current
        currents[b]-=current
        rows.append([name,a,b,float(r),float(drop),float(current*1000),float(p*1000)])
    amps=currents["VCC"]
    if (amps<=0 or currents["GND"]!=-amps or any(currents[k] for k in names)
            or power!=amps*voltage or not all(0<=v<=voltage for v in known.values())):
        raise ArithmeticError("节点电流或功率复核失败。请检查输入。")
    values={k:float(known[k]) for k in ["VCC",*names,"GND"]}
    return dict(volts=values,ohm=float(voltage/amps),ma=float(amps*1000),mw=float(power*1000),branches=rows)


def analyse(text):
    spec=parse(text)
    if not spec:return None
    voltage,parts,kind,reference=spec
    network=exact_network(voltage,parts)
    volts=network["volts"]
    network["reference"]=reference
    title=kind+"    /    "+str(len(parts))+" 支路"
    value=f"等效 {network['ohm']:.6g} Ω"
    if not reference:value+=f"    ·    {network['ma']:.6g} mA    ·    {network['mw']:.6g} mW"
    method={"电阻串联":"各支路电流相同，等效电阻等于各阻值之和。",
            "电阻并联":"各支路电压相同，等效电导为各支路电导 1/R 之和。"}
    steps=["未给电源电压。仅用 1 V 测试源求等效电阻，图中电流与功率均按 1 V 计算。" if reference else
           f"以 GND 为 0 V，VCC 为 {float(voltage):.6g} V。电流正方向按输入端点顺序。",
           method.get(kind,"对每个内部节点写出 Σ(V节点 − V相邻) / R = 0，联立求电位。"),
           "节点电位    "+"    ·    ".join(f"{k} {v:.6g} V" for k,v in volts.items() if k not in ("VCC","GND"))
           if len(volts)>2 else "各支路均跨接在 VCC 与 GND 之间。",
           f"R等效 = V源 / I源 = {float(voltage):.6g} V / {network['ma']:.6g} mA ≈ {network['ohm']:.6g} Ω。",
           f"各节点电流守恒，电源供电功率与各支路功耗之和均为 {network['mw']:.6g} mW。"]
    table=[["编号","起点","终点","阻值 / Ω","压降 / V","电流 / mA","功率 / mW"]]
    table.extend([*r[:3],*(f"{v:.7g}" for v in r[3:])] for r in network["branches"])
    from .lesson import Answer,reusable
    # Only a real, explicitly supplied source and a matching star of two or three
    # branches can be carried into the physical divider editor without changing values.
    circuit=None
    if not reference and len(volts)==3 and len(parts) in (2,3):
        node=next(k for k in volts if k not in ("VCC","GND"))
        top=[r for _,a,b,r in parts if {a,b}=={"VCC",node}]
        bottom=[r for _,a,b,r in parts if {a,b}=={node,"GND"}]
        if len(top)==1 and len(bottom)==len(parts)-1:
            circuit=reusable("divider",mv=voltage*1000,top=top[0],bottom=bottom[0],
                             load=bottom[1] if len(bottom)>1 else 0)
    return Answer(title,value,steps,"仅作理想直流计算。负值表示实际方向相反。未核对元件额定功率、温升、电源容量或实物接线。",
                  table=table,network=network,circuit=circuit)


def question(network,source,selected,resistance):
    def number(x):return f"{x:.6f}".rstrip("0").rstrip(".")
    lines=[f"电阻网络 {number(source)} V"]
    for name,a,b,value,*_ in network["branches"]:
        r=resistance if name==selected else value
        lines.append(f"{name} {a} {b} {number(r)} Ω")
    return "\n".join(lines)


def studies(answer):
    """Two reproducible study routes for networks without a physical-board template."""
    net=answer.network
    # Change one branch only. Do not infer that a normalized test source is real.
    tag,_,_,r,*_=net["branches"][-1]
    new_value=r*2 if r<=5e7 else r/2
    other=analyse(question(net,net["volts"]["VCC"],tag,new_value))
    unit_note="题目没有给电源，沿用 1 V 归一化测试源。" if net["reference"] else ""
    caution=unit_note+"保留计算与端点表。需继续选型并绘制接线，未自动制板或上电。"
    return [
        dict(name="逐节点测量计划",level="入门",target="study",estimate="先复用已有仪表，选型后核价",
             detail=f"按原网表核对 {len(net['branches'])} 个电阻的阻值和节点电位。理论等效电阻 {net['ohm']:.6g} Ω。记录实际条件与偏差。",
             risk=caution,calculation=answer.markdown()),
        dict(name="单支路对照实验",level="进阶",target="study",estimate="同一电路，增加一个对照阻值",
             detail=f"只将 {tag} 从 {r:.7g} Ω 改为 {new_value:.7g} Ω，等效电阻从 {net['ohm']:.6g} Ω 变为 {other.network['ohm']:.6g} Ω。比较各支路电流。",
             risk=caution,calculation=answer.markdown()+"\n\n## 改值对照\n\n"+unit_note+"\n\n"+other.markdown())]
