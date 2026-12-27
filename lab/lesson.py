"""Small, inspectable calculators. No eval, implicit units, or outbound calls."""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Answer:
    title: str
    value: str
    derivation: list[str]
    caution: str
    axes: list[str] = field(default_factory=list)
    curve: list[list[float]] = field(default_factory=list)
    table: list = field(default_factory=list)
    circuit: dict | None = None
    network: dict | None = None

    def markdown(self):
        block=""
        if self.table:
            rows=[self.table[0],["---"]*len(self.table[0]),*self.table[1:]]
            block="\n\n"+"\n".join("| "+" | ".join(map(str,row))+" |" for row in rows)
        return (f"### {self.title}\n\n**{self.value}**\n\n" +
                "\n".join(f"{i}. {line}" for i, line in enumerate(self.derivation, 1)) +
                f"\n\n{self.caution}"+block)

    def data(self):
        return asdict(self)


EXERCISES = (
    "3.3 V 供电，红灯 LED 压降 2 V，目标 5 mA，限流电阻选多大？",
    "RC 低通，R = 10 kΩ，C = 100 nF，求截止频率和阶跃响应",
    "5 V 分压，上臂 10 kΩ，下臂 15 kΩ，输出是多少？",
    "12 V 加在 2.2 kΩ 上，电流和功耗是多少？",
    "求 Y = (A & !B) | C 的真值表",
)
UNIT = re.compile(r"(?<![\d.])([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(M|兆|[kK千]|[m毫]|[μµu微]|[n纳]|[p皮])?\s*(Ω|Ω|欧姆|欧|[Oo][Hh][Mm][Ss]?|[vV伏]|[aA安]|[fF法])(?![a-zA-Z])")
MULTIPLE = {"": 1., "M": 1e6, "K": 1e3, "k": 1e3, "m": 1e-3, "u": 1e-6, "μ": 1e-6, "µ": 1e-6,
            "n": 1e-9, "p": 1e-12, "兆": 1e6, "千": 1e3, "毫": 1e-3, "微": 1e-6, "纳": 1e-9, "皮": 1e-12}


def quantities(prompt):
    data = {"v": [], "r": [], "i": [], "c": []}
    # Allow conventional resistor suffixes such as 10k and 2.2K.
    prompt = re.sub(r"(\d)\s*([kK])(?=\s*(?:[,，。、+；\s？?]|$))",r"\1\2Ω",prompt)
    for found in UNIT.finditer(prompt):
        number, prefix, unit = found.groups()
        val = float(number) * MULTIPLE[prefix or ""]
        if not 1e-15 <= val <= 1e12:
            raise ValueError("请用正的有限数值，并检查单位和数量级。")
        kind = "v" if unit in "vV伏" else "i" if unit in "aA安" else "c" if unit in "fF法" else "r"
        data[kind].append(val)
    return (data[k] for k in ("v", "r", "i", "c"))


def series_up(r):
    return min(x * 10.0**k for k in range(-12, 30) for x in
               (1, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2)
               if x * 10.0**k >= r * (1 - 1e-12))


def reusable(kind,**values):
    """Only transfer parameters exactly representable by the project editor."""
    from .spec import validate
    if any(abs(x-round(x))>1e-7 or (x!=0 and not round(x)) for x in values.values()):return None
    try:return validate(dict(version=1,type=kind,**{k:round(v) for k,v in values.items()}))
    except ValueError:return None


def rc(resistance, capacitance):
    tau = resistance * capacitance
    freq = 1 / (2 * math.pi * tau)
    return Answer("一阶 RC 低通", f"{freq:.5g} Hz   ·   τ = {1000*tau:.5g} ms",
                  [f"τ = R × C = {resistance:g} Ω × {capacitance:g} F = {tau:.6g} s。",
                   f"截止频率 fc = 1 / (2π τ) = {freq:.6g} Hz。",
                   f"阶跃输出 Vout / Vin = 1 − exp(−t/τ)。在 {tau*1000:.5g} ms 达到 63.2%，5τ 达到 99.3%。"],
                  "假定电容初始电压为零、理想阶跃与高阻负载。曲线由解析式生成。",
                  ["时间 / ms", "输出 / %"], [[1000*tau*i/20,100*(-math.expm1(-i/20))] for i in range(101)],
                  circuit=reusable("rc",r=resistance,nf=capacitance*1e9))


def solve(text: str) -> Optional[Answer]:
    """Return None for open questions, reject incomplete supported exercises."""
    text = text.strip()
    if len(text)>8000:
        return None
    from .logic import solve_logic
    logic=solve_logic(text)
    if logic:
        variables=", ".join(logic.header[:-1])
        terms=", ".join(map(str,logic.on)) or "无"
        return Answer("组合逻辑真值表",f"{logic.header[-1]} = {logic.expression}   ·   {len(logic.on)} / {len(logic.rows)} 组为高",
                 ["按 "+variables+" 顺序从高位到低位枚举输入。",
                  "优先级从高到低为非 !、与 &、异或 ^、或 |，括号优先。","输出为 1 的最小项编号为 "+terms+"。"],
                  "理想稳态组合逻辑，未模拟门延时、冒险和保持时间。",table=[logic.header,*logic.rows])
    if re.search(r"(?:\d|\.)[eE][+\-]?\d|(?:\d|\.)(?:\s*[-~到至–]\s*)\d|[±~≈]\s*\d|[交市]电|交流|有效值",text):
        return None
    from .resistive import analyse
    network=analyse(text)
    if network:return network
    v, r, current, cap = quantities(text)
    if re.search(r"串并联|RLC|二阶|有源|多阶|电感|桥式|内阻|恒压源|串接|漏电|稳压管|带通|高通|正弦|公差|温漂|容差|三极管|运放|恒流|多个|两颗|颗串联",text,re.I):
        return None
    if "分压" in text and re.search(r"负载|带载|带负荷|R[Ll]\b",text):
        if re.search(r"空载|无负载|不带负载|上臂并联|与上臂",text):return None
        if len(v)!=1 or len(r)!=3 or cap or current:
            raise ValueError("带载分压需要电源电压、上臂、下臂和与下臂并联的负载。例  5 V 分压，上臂 10 kΩ，下臂 15 kΩ，负载 10 kΩ。")
        order=list(re.finditer(r"上臂|下臂|负载(?:电阻)?|R[Ll](?=\s*=)",text))
        if len(order)!=3 or not {"上臂","下臂"}.issubset(x[0][:2] for x in order):
            raise ValueError("请分别用上臂、下臂、负载标出三个阻值，负载接下臂两端。")
        named={}
        for k,token in enumerate(order):
            part=text[token.end():order[k+1].start() if k+1<len(order) else None]
            _,res,_,_=quantities(part)
            if len(res)!=1:raise ValueError("请在每个器件名后写阻值及单位。")
            named[token[0][:2] if token[0] in ("上臂","下臂") else "负载"]=res[0]
        a,b,load=named["上臂"],named["下臂"],named["负载"]
        par=b*load/(b+load)
        out=v[0]*par/(a+par)
        ideal=v[0]*b/(a+b)
        return Answer("带载电阻分压",f"{out:.5g} V   ·   空载 {ideal:.5g} V",
                      [f"下臂与负载并联，等效下臂 R = {b:g} × {load:g} / ({b:g} + {load:g}) = {par:.5g} Ω。",
                       f"Vout = Vin × R / (R上 + R) = {out:.6g} V。",
                       f"负载电流 {out/load*1000:.5g} mA，相对空载输出下降 {(1-out/ideal)*100:.4g}%。"],
                      "假设电源和电阻理想，负载是接在下臂两端的纯电阻。实际测量要计入仪表内阻。",
                      ["输入 / V","输出 / V"],[[v[0]*n/40,out*n/40] for n in range(41)],
                      circuit=reusable("divider",mv=v[0]*1000,top=a,bottom=b,load=load))
    if re.search(r"并联|负载为|负载电阻",text):
        return None
    if re.search(r"LED|发光二极管|限流电阻", text, re.I):
        if len(v)!=2 or len(current)!=1 or cap or r:
            if not v and not current:return None
            raise ValueError("单颗 LED 限流题需要供电电压、正向压降和目标电流。例：3.3 V，2 V，5 mA。")
        supply, vf = v
        if re.search(r"(?:压降|正向|Vf)[^0-9]{0,6}\d.*(?:电源|供电|Vcc)",text,re.I):
            supply,vf=vf,supply
        if supply <= vf:
            raise ValueError("供电须高于 LED 正向压降。请核对输入顺序和电源余量。")
        if current[0] > .02 or supply>24:
            raise ValueError("此计算器仅支持单颗小信号 LED，目标不超过 20 mA 且电源不超过 24 V。请另行评估驱动和散热。")
        ideal = (supply-vf)/current[0]
        choice = series_up(ideal)
        real = (supply-vf)/choice
        return Answer("LED 串联限流", f"{choice:g} Ω   ·   约 {real*1000:.3g} mA",
                      [f"电阻分担 {supply:g} − {vf:g} = {supply-vf:.4g} V。",
                       f"R = (Vs − Vf) / I = {ideal:.5g} Ω。向上取 E12 常用值 {choice:g} Ω。",
                       f"复核 I = {real*1000:.5g} mA，电阻功耗 I²R ≈ {real*real*choice*1000:.4g} mW。"],
                      "仅按标称值计算。实际请核对最低正向压降、电阻公差和引脚允许电流。单独串联电阻后再通电。")
    if cap or re.search(r"\bRC\b|低通|时间常数", text, re.I):
        if len(r)!=1 or len(cap)!=1 or current or len(v)>1:
            if not r and not cap:return None
            raise ValueError("一阶 RC 低通题需要一组 R、C，例：10 kΩ 和 100 nF。")
        if re.search(r"直流偏置|输出电压|充电到|放电|阻抗|相位|衰减",text):return None
        return rc(r[0],cap[0])
    if "分压" in text or len(r)==2 and "上臂" in text:
        if len(v)!=1 or len(r)!=2 or current:
            raise ValueError("空载分压题需要输入电压、上臂和下臂两个电阻，例：5 V，10 kΩ，15 kΩ。")
        a,b=r
        if re.search(r"下臂.*上臂",text):a,b=b,a
        i=v[0]/(a+b)
        return Answer("空载电阻分压",f"{i*b:.5g} V",
                      [f"上臂 {a:g} Ω 接输入，下臂 {b:g} Ω 接地，取中点。",
                       f"Vout = Vin × R下 / (R上 + R下) = {v[0]:g} × {b:g} / {a+b:g} V。",
                       f"串联电流 {i*1000:.4g} mA，等效输出电阻 {a*b/(a+b):.5g} Ω。"],
                      "负载接入后要把负载与下臂并联。输出不保证满足数字输入或 ADC 的限值。",
                      ["输入 / V","输出 / V"],[[v[0]*n/40,i*b*n/40] for n in range(41)],
                      circuit=reusable("divider",mv=v[0]*1000,top=a,bottom=b,load=0))
    if not re.search(r"功[率耗]|电阻|电压|电流|欧姆定律|求[UIR]|多少[伏安欧]",text,re.I):
        return None
    if sorted([len(v),len(r),len(current)])!=[0,1,1]:
        return None
    u=v[0] if v else r[0]*current[0]
    i=current[0] if current else u/r[0]
    resistance=u/i
    missing=f"{i*1e3:.5g} mA" if not current else f"{resistance:.5g} Ω" if not r else f"{u:.5g} V"
    return Answer("欧姆定律与功率",f"{missing}   ·   {u*i*1e3:.5g} mW",
                  [f"U = IR = {u:.5g} V，R = U/I = {resistance:.5g} Ω。",
                   f"I = U/R = {i:.5g} A。", f"P = UI = {u*i:.5g} W。"],
                  "假定线性纯电阻及直流稳态。选用器件前应核对额定值与散热条件。")
