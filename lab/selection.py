"""Compare board capabilities with normalized engineering needs. No project name routing."""
from __future__ import annotations
from .target_tools import missing
from .targets import BOARDS, board

FORMAT = """按工程需求填 JSON 对象。所有数量为正整数或 0，未知能力留空省略。
inputs 至少所需的独立数字输入数（只有选用旋钮时可填 0）、pot 布尔表示 1 个 B10K 线性电位器、leds 至少需要的指示灯数、servo 布尔、oled 布尔、hx711 布尔、ram 最小静态 RAM 字节、voltage 仅 "5V" 或 "3V3" 表示硬性逻辑电平、swd 布尔表示必须在工作台内 ST-Link 写入读回、prefer 可填已有或偏好板卡键。仅硬约束写入 voltage / ram / swd，不能把 5 V USB 供电误作逻辑电平。内置驱动未覆盖的必需能力写入 unsupported 短文本数组（如 Wi-Fi 或音频），只能给研究路线。"""

def needs(values):
    if not isinstance(values,dict) or set(values)-{"inputs","leds","servo","oled","hx711","ram","voltage","swd","prefer","unsupported","pot"}:
        raise ValueError(FORMAT)
    out = dict(values)
    for k,v in out.items():
        if k=="prefer":
            board(v)
        elif k=="unsupported":
            if not isinstance(v,list) or len(v)>16 or any(not isinstance(x,str) or not 0<len(x.strip())<=50 for x in v):
                raise ValueError(FORMAT)
        elif k=="voltage":
            if v not in ("5V","3V3"):
                raise ValueError(FORMAT)
        elif k in ("inputs","leds","ram"):
            if type(v)!=int or not 0<=v<=2**31:
                raise ValueError(FORMAT)
        elif type(v)!=bool:
            raise ValueError(FORMAT)
    return out


def allocation(b,req):
    """Conditional maxima. Keep all other requests fixed, including signal level and OLED.
    Power here is the lower bound with passive buttons. Device types are checked on allocation.
    """
    n,lights = req.get("inputs",1),req.get("leds",0)
    fixed = 2 + sum(req.get(k,0)*v for k,v in (("oled",4),("servo",3),("hx711",6),("pot",4)))
    load = (40 if b.rail=="5V" else 30)*req.get("oled",0) + 20*req.get("hx711",0) + int(req.get("pot",False))
    sense,lamp = (3,4) if b.rail=="5V" else (2,3)
    available = b.digital_limit(pot=req.get("pot",False),servo=req.get("servo",False))
    return dict(columns=fixed+3*n+4*lights,min_mA=load+sense*n+lamp*lights,
                max_leds_for_inputs=max(0,min(len(b.lamps),(63-fixed-3*n)//4,(100-load-sense*n)//lamp)),
                max_inputs_for_leds=max(0,min(available,(63-fixed-4*lights)//3,(100-load-lamp*lights)//sense)))


def conflicts(b, req):
    errors = ["缺少驱动或回放模型 · "+x for x in req.get("unsupported",[])]
    if req.get("voltage",b.rail)!=b.rail:errors.append("电平不匹配，板端为 "+b.volts)
    n, lights = req.get("inputs",1), req.get("leds",0)
    count = b.digital_limit(pot=req.get("pot",False),servo=req.get("servo",False))
    minimum=0 if req.get("pot") and b.knob else 1
    if not minimum<=n<=count:errors.append(f"本配置可接 {minimum}–{count} 路输入")
    if req.get("pot") and not b.knob:errors.append("尚无旋钮采样驱动")
    if lights>len(b.lamps):errors.append(f"本驱动最多 {len(b.lamps)} 路指示灯")
    if req.get("hx711") and not b.bridge:errors.append("没有全桥驱动")
    if req.get("swd") and not b.legacy:errors.append("没有 ST-Link 写入及读回支持")
    reserve = {"avr":384, "stm32":1024, "pico":8192, "pio":98304}[b.backend]
    if req.get("ram",0)>b.sram-reserve:errors.append(f"RAM 不足，共 {b.sram} B，还要为栈和运行时留余量")
    used = allocation(b,req)
    if used["columns"]>63:errors.append(f"载板需 {used['columns']} 列，最多 63 列")
    if used["min_mA"]>100:errors.append(f"逻辑附加预留至少 {used['min_mA']} mA，最多 100 mA")
    return errors


def compare(values):
    req = needs(values)
    rows = []
    for b in BOARDS.values():
        issues = conflicts(b,req)
        absent = missing(b)
        # Approximate board floor only. Inventory credit requires an explicitly
        # preferred board. Full BOM prices always come from the realized circuit.
        cost = b.price[0]+(15 if b.legacy else 0)
        if req.get("oled"):
            cost += 48 if b.rail=="5V" else 8
        if req.get("pot"):cost+=2
        rows.append(dict(target=b.key, knob=b.knob, adc_max=b.adc_max, name=b.name, tool=b.tool, logic=b.rail, ram=b.sram,
                         capacity=b.maximum, missing=absent, conflicts=issues, fit=b.fit, floor=cost,
                         **allocation(b,req)))
    return sorted(rows, key=lambda x:(bool(x["conflicts"]), x["target"]!=req.get("prefer"),
                                     bool(x["missing"]), x["floor"], -x["ram"]))


def resolve(key, values=None, reason=""):
    req = needs({} if values is None else values)
    rows = compare(req)
    if key=="auto":
        key = rows[0]["target"]
    b = board(key)
    entry = next(x for x in rows if x["target"]==key)
    if errors:=entry["conflicts"]:
        viable = [x["target"] for x in rows if not x["conflicts"]]
        details=[]
        for item in rows:
            if item["conflicts"] and not conflicts(board(item["target"]),dict(req,leds=0)):
                details.append(f"{item['target']} 保持输入不变最多 {item['max_leds_for_inputs']} 灯")
            elif item["conflicts"] and not conflicts(board(item["target"]),dict(req,inputs=1)):
                details.append(f"{item['target']} 保持灯数不变最多 {item['max_inputs_for_leds']} 输入")
        hint="可比较 "+" / ".join(viable)+"。" if viable else ""
        if details:hint+="；".join(details)+"。"
        raise ValueError(f"{b.name} 不满足本组参数。"+"，".join(errors)+"。"+hint+
                         "保留用户硬要求，优先调整自行估计的可选数量，再调用 boards / propose。全部组合都不满足才考虑研究方案。")
    if not isinstance(reason,str) or len(reason)>500:
        raise ValueError("选型理由应为 500 字以内的文字。")
    return dict(target=key, needs=req, reason=reason.strip() or b.fit)


def verify_needs(b, spec, values):
    """Proposals express minimum needs. Do not lose channels during hand-off."""
    required=needs(values)
    errors=conflicts(b,required)
    for k,label in (("inputs","输入"),("leds","指示灯")):
        minimum=required.get(k,0)
        if len(spec[k])<minimum:errors.append(f"已选方案至少需 {minimum} 路{label}")
    for k,label in (("servo","位置舵机"),("oled","OLED"),("hx711","HX711"),("pot","线性旋钮")):
        if required.get(k) and not spec.get(k):errors.append(f"已选方案需要 {label}")
    if errors:raise ValueError("与已选方案不符。" + "。".join(errors)+"。请修正设计或重新比较。")


def summary(b):
    return (f"{b.name}  ·  {b.chip}  ·  {b.tool}  ·  {b.volts}  ·  "
            f"RAM {b.sram//1024} KiB  ·  至多 {b.maximum} 路数字输入")
