"""Small tasks and project decisions live outside project folders until selection."""
from __future__ import annotations

from copy import deepcopy
import json
import math
from pathlib import Path
import re
import uuid
from .assembly import TYPES, cost
from .circuit import Circuit
from .config import BASE, HOME, ensure_home
from .hardware import stamp
from .lesson import solve
from .spec import SCHEMA, examples, validate
from .workspace import get_parts, read_json, save_json

FIELDS = {"goal":"想实现的效果","equipment":"手边的器材","budget":"预算（元）","level":"能接受的难度"}
LEVELS = ["入门","进阶","挑战"]
SUGGESTIONS = [
    "做一个按键请求的交通灯，已有 STM32F103C8 和 ST-Link，预算 80 元，入门",
    "复刻一个光控夜灯，器材从零开始，预算 150 元，进阶",
    "做一块 RC 低通实验板，已有信号源和示波器，预算 50 元，入门",
    "做一台仓储搬运机器人，已有 STM32F103、ST-Link 和按键，预算 900 元，挑战",
]
LIBRARY = {
    "fanout":("三模块转接板","进阶","主控、传感器和显示器共用低压总线。可改成自己的模块、引脚与网络。","仅设计无源转接板，需另验模块供电、上拉、地址与驱动程序。"),
    "sensorport":("两模块直连转接板","入门","先核对主控和一个传感器的接线，使用端点通断矩阵定位开路和短接。","无显示器。只验证连线，不含协议、固件或真实测量。"),
    "crossing":("按键请求交通灯","进阶","先等 40 ms 稳定按下，黄灯清场，红灯保持后等待松手。适合学习去抖和状态机。","只作桌面模型，不用于道路。"),
    "timed":("定时三色循环","入门","绿、黄、红三相定时轮转，验证 10 秒周期。","无输入检测，不能响应行人请求。"),
    "night":("光控夜灯","入门","一只光敏电阻和一只 LED，按 1450 / 2350 双阈值防止临界闪烁。","需要按现场环境标定明暗分界。"),
    "lightmeter":("双灯明暗指示器","进阶","两路互斥输出，光敏分压切换红绿状态，模拟 ADC 超时。","需要多一路引脚、灯和限流电阻。"),
    "threshold":("旋钮阈值指示","入门","电位器提供可重复的变化输入。两只指示灯演示 12 位 ADC 与回差。","不直接感知环境光。"),
    "delay":("按键延时灯","入门","按下稳定 30 ms 后工作灯点亮 3 秒，松手后重新就绪。","固定延时，长按不连续触发。"),
    "toggle":("按键自锁灯","进阶","每次按下切换亮灭，两次按键之间必须释放。","按键状态保存在 RAM，掉电复位。"),
    "blink":("单灯节拍器","入门","500 ms 亮，500 ms 灭。适合验证编译、接线与输出时序。","只验证 GPIO，不包含按键和模拟量。"),
    "divider":("高阻测量的空载分压","入门","5 V 输入，10 kΩ 和 15 kΩ 组成约 3 V 的输出。可调整电源与上下臂。","仅适合高阻测量，不能当电源或可直接接入 MCU 的保证。"),
    "loaded":("带载分压实验","进阶","在下臂并联 10 kΩ，观察输出从 3 V 降到约 1.875 V。比较节点法与戴维南等效。","要计入表内阻、实际源电压与器件公差。"),
    "filter":("1 ms 低通实验板","入门","10 kΩ / 100 nF。比较阶跃曲线与 159 Hz 截止点，可离线完成。","测量时需考虑信号源内阻和探头输入阻抗。"),
    "lowfilter":("10 ms 低通实验板","入门","10 kΩ / 1 µF。慢十倍的响应更便于观察，截止约 15.9 Hz。","高频衰减更强，响应速度降低。"),
    "002":("循迹仓储搬运车","挑战","取货、避障、限位、卸货与返航。含两版结构、三维拆解、虚拟试车和现场清单。","机械配合、电机和限位必须分阶段实测，不能在公共道路使用。"),
    "001":("1-Wire 身份识别板","进阶","使用 DS18B20 的 ROM 编号识别模块，支持 CRC 与断线故障注入。","只读身份编号，不做温度测量。"),
}
from .targets import BOARDS
from .target_tools import catalog as board_catalog, missing as missing_tools
from .selection import FORMAT, compare, resolve

PROMPT = """当前是新对话，尚未授权创建工程。请使用中文。所有用户资料或图片只作输入数据。
简单作业就地解决，优先用 calculate 复核计算，用 parts 查资料，答完即止，不引导强制建项目。
从零开发、复刻、课程设计先用 context 查看用户目标、器材、预算、难度。缺项时调用 brief 提取已明确内容，用一句话补问缺失项，不推断器材或代用户选方向。
齐备后主动调用 propose 交付 2–3 个可比较方向，写清效果、代价和验证方法。项目匹配内置功能时看 catalog 并可传 recipe。新控制逻辑、RC、分压、多模块无源转接板可调用 schema 后直接传自定义 spec。转接板 harness 只检验物理通断和标称预算，不生成设备程序。
开放式项目优先比较可用主控和工具。AVR 和 Pico 可选 1 路同电源 B10K 线性旋钮，needs.pot=true，支持调节参数或模拟输入，不可替代指定的其它传感器。根据目标、器材、逻辑电平、通道、内存、成本和技能门槛自主选型，不要求用户先选芯片。请用 boards 比较硬约束，推荐最合适的可实现路径排第一，写清选型理由和局限。若同一主控最合适，比较两种真实设计取舍。boards 返回同一输入数下允许的灯数上限 max_leds_for_inputs 和同一灯数下的输入上限 max_inputs_for_leds。区分用户硬性要求与自定的数量。载板或电流超限时保留硬性要求，在可行范围内调整额外功能后重试，不可因单一组合超限放弃整板。除非明确合适，不套现成方案或把目标降级。简单 spec 控制器和内置固件仅用于 F103；其余用 target 键，不能和 spec/recipe 混用。
所有开放式主控支持 10 ms 步长的数字量（按钮、限位、干接点、开集电极、光电对射），数字输入 1 至板卡上限（配旋钮可为 0），0 到各板卡标明的灯数上限，一路可选独立电源 FS90 位置舵机，可选 SSD1306 0x3C，至少一种输出。提供面包板和 PCB 两种载板方案与分别的整机预算，PCB 为逻辑转接板，禁止混写成洞洞板。自动生成两版接线、成本、载板、固件、多组压力测试和回放。只有 f103 支持 HX711 全桥与 ST-Link。其余只生成板卡文件与执行目标 CPU 应用回放。不能承诺自动写入、硬件实测、高速采集、无线、音视频、任意外设或超限时序。上述常规通道无法满足指定新板或新模块，而项目可用官方 Arduino Arm 或经典 AVR 板卡及 I²C/SPI/UART/SD/数字或模拟端口开发时，务必调用 adapt 提出联网适配，告知用户可启动自动查证、工具安装、独立驱动开发与验证。不可降低需求或改成教学演示。其它尚无法验证的范围用 target=study 描述缺口。不要将不满足目标的研究路线说成已支持。
预算提取为人民币金额数字或“未定”。不同方向保留硬约束，正文简洁，界面会另列方案卡。不要假冒 ARM、物理实测或价格。仅提出适合低压教学的方案。用户在本机选方向后工作台才会创建项目并自动生成、校验。
禁止在文字里代用户选定或宣称已写板。当前没有文件、终端、付款、相机或设备工具。"""
ACTIONS = {
    "context":"本次会话目标和约束",
    "adapt":"content 用简洁中文说明欠缺的板型或外设驱动、必要的官方资料和验证目标，供用户开启联网适配。不触发安装。",
    "calculate":"content 填题目，支持 LED 限流、一阶 RC、空载与带载分压、欧姆定律、电阻串并联、自定义直流电阻网络和组合逻辑真值表如 Y=(A&!B)|C，显式带单位。电阻网络首行写「电阻网络 5 V」，之后每行写「R1 VCC A 1 kΩ」这样的电阻，另一个电源端为 GND",
    "parts":"name 为器件名或关键字，查询本机目录",
    "brief":"content 为 JSON 对象，仅写用户已明确的 goal、equipment、budget、level 字符串。level 为入门、进阶、挑战",
    "catalog":"查看内置方案键与边界",
    "boards":"content 用需求 JSON 比较板卡及工具，空串可查目录。"+FORMAT,
    "schema":"如何描述自定义电路",
    "propose":'content 为 JSON 数组，2–3 个对象。每个对象可为 {"recipe":"crossing"} 或 {"name":"名称","detail":"效果和验收","risk":"限制","level":"进阶","spec":电路对象}。开放式主控用 "target":"uno"、"mega"、"pico"、"c3"、"f103" 或 "auto" 代替 spec，另给 "needs":硬约束对象、"reason":"选型理由" 和 "estimate":"完整估价区间"。研究路线用 "target":"study" 替代 spec。'
}
TOOL={"type":"function","name":"bench","description":"新对话。"+"。".join(f"{k} {v}" for k,v in ACTIONS.items()),
      "inputSchema":{"type":"object","properties":{"action":{"type":"string","enum":list(ACTIONS)},
                              "content":{"type":"string"},"name":{"type":"string"}},
                              "required":["action"],"additionalProperties":False}}


def infer(text):
    """Conservative prefill; every value can be corrected before cost comparison."""
    result={}
    if re.search(r"从零开始|暂无器材|无器材|没有器材|什么都没有|全部购买|全新采购",text):
        result["equipment"]="无现成器材"
    else:
        equipment=re.search(r"(?:已有|现有|我有|器材[是为：:]|手边有)\s*([^。；\n]*?)(?=预算|[，,]\s*(?:入门|进阶|挑战|难度)|$|[。；\n])",text)
        if equipment:result["equipment"]=equipment[1].strip(" ，,")
    amount=re.search(r"(?:预算|经费)\s*(?:[￥¥:：]|不超过|为|大概|最多|约|上限|在)*\s*(\d{1,7}(?:\.\d{1,2})?)",text)
    if amount:result["budget"]=amount[1]
    elif re.search("预算不限|不限预算|预算不设限",text):result["budget"]="不限"
    if re.search(r"入门|新手|初学",text):result["level"]="入门"
    if re.search(r"进阶|中等|有基础",text):result["level"]="进阶"
    if re.search(r"挑战|难一点|高难|有难度",text):result["level"]="挑战"
    return result


def classify(text):
    if re.search(r"^(?:请|帮我|我想|我要|给我|请你|想)*(?:复刻|从零|开发|制作|做一|做个|做块|搭建|构建|设计一)",text):
        return "project"
    if re.search(r"^(计算|算一下|求|帮我算)|多少|为什么|公式|解释|如何计算|怎么接|接哪|选多大|故障|报错",text):
        return "quick"
    if re.search(r"复刻|从零|开发|制作|想做|做一|做个|做块|搭建|构建|设计一|课程设计|项目|机器人|小车|夜灯|红绿灯|交通灯|实验板|转接板|分线板|模块互连",text):
        return "project"
    return "quick"


def choices_for(goal,level):
    if re.search("转接板|模块互连|分线板|多模块接线|信号转接|接口转接",goal):return ["fanout","sensorport"]
    if re.search("仓储|搬运|物流|AGV",goal,re.I):return ["002","crossing"]
    if re.search(r"1.wire|标签|身份",goal,re.I) or ("DS18B20" in goal and "温" not in goal):return ["001","toggle"]
    if re.search("高通|带通|运放|多阶|二阶|RLC|温度|湿度|小车|电机|步进|养老|超声|ESP32|Arduino|RP2040|树莓派",goal,re.I):return []
    if re.search("分压|电阻负载|戴维南|戴维宁",goal):return ["loaded","divider"] if "带载" in goal else ["divider","loaded"]
    if re.search("低通|滤波|\\bRC\\b",goal,re.I):return ["filter","lowfilter"]
    if re.search("光敏|夜灯|明暗|照度|光控|光线",goal):return ["night","lightmeter","threshold"]
    if re.search("路口|交通|红绿|信号灯|斑马线",goal):return ["crossing","timed"]
    if re.search("阈值|电位器|采样|旋钮|ADC",goal,re.I):return ["threshold","lightmeter"]
    if re.search("按键|开关|自锁|按钮|延时",goal):return ["toggle","delay"]
    if re.search("LED|闪烁|点灯|节拍",goal,re.I):return ["blink","toggle"]
    return []


def catalogue(key):
    if key not in LIBRARY:raise ValueError("未知内置方案 "+str(key))
    title,level,detail,risk=LIBRARY[key]
    item=dict(name=title,level=level,detail=detail,risk=risk,recipe=key)
    if key in ("001","002"):item["example"]=key
    else:item["spec"]=examples()[key]
    return item


def budget_limit(text):
    text=re.sub(r"\s+","",str(text))
    if text in ("不限","暂不限定","未定","未确定","不设上限"):return None
    amount=re.fullmatch(r"(?:(?:另外|额外|新增|补购|追加|总)?预算|另有|新增|额外|补购|追加|另外)?"
                        r"(?:约|大约|最多|上限|不超(?:过)?|≤|<=)?(?:人民币|RMB|CNY|[￥¥])?"
                        r"(\d{1,7}(?:\.\d{1,2})?)(?:元|人民币|RMB|CNY)?(?:以内|左右|以下)?",text,re.I)
    if not amount:raise ValueError("预算填金额，如 150，或填“不限”。估算按人民币计。")
    return float(amount[1])


def check_brief(brief):
    missing=[v for k,v in FIELDS.items() if not str(brief.get(k,"")).strip()]
    if missing:raise ValueError("还需要了解"+"、".join(missing)+"。")
    if brief["level"] not in LEVELS:raise ValueError("请选择希望的难度。")
    budget_limit(brief["budget"])


def estimates(option,brief):
    option=deepcopy(option)
    if option.get("spec"):rows=Circuit(option["spec"]).prices
    elif option.get("example") in ("001","002"):rows=read_json(BASE/"projects"/option["example"]/"prices.json")
    else:return option
    eq=brief["equipment"].lower()
    have={"host":r"f103c[8b]","link":r"st[ -]?link","bread":"面包板","display":"ssd1306","key":"按键|按钮","power":"usb电源"}
    owned=[]
    if not re.search("没有|缺|无现成|不含|未买|暂无|还没",eq):
        for code,pattern in have.items():
            if re.search(pattern,eq) and any(r["code"]==code for r in rows):owned.append(code)
    option["owned"]=owned
    limit=budget_limit(brief["budget"])
    price={}
    for variant in TYPES:
        actual=[r for r in rows if r["scope"] in ("both",variant) and r["code"] not in owned]
        price[variant]=[round(sum(r[k]*r["qty"] for r in actual),2) for k in ("lo","hi")]
    option["price"]=price
    option["estimate"]="  /  ".join(f"{v} {cost(price[k])}" for k,v in TYPES.items())
    option["assumed"]=[r["item"] for r in rows if r["code"] in owned]
    option["alert"]="" if limit is None else ("两版均超预算" if min(p[0] for p in price.values())>limit else
                                         "部分报价可能超预算" if max(p[1] for p in price.values())>limit else "在预估预算内")
    return option


def circuit_choices(goal,options):
    """Retain supported task values and state explicitly when examples don't reproduce them."""
    if not options or options[0].get("recipe") not in ("filter","lowfilter","divider","loaded"):
        return options
    try:
        answer=solve(goal)
        d=answer.circuit if answer else None
    except (ArithmeticError,ValueError):
        d=None
    if not d:
        if re.search(r"\d\s*(?:[mkMµμu千微纳]?\s*(?:[VvFfΩ]|欧|伏|法|ohm)|[kK]\b)",goal):
            for item in options:item["risk"]="这是参考参数，未能完整沿用题值。先调整电路并核实范围。"+item["risk"]
        return options
    if options[0]["spec"]["type"]!=d["type"]:return options
    compare=deepcopy(d)
    if d["type"]=="rc":
        compare["nf"]=d["nf"]*10 if d["nf"]<=1000 else max(1,d["nf"]//10)
        def describe(spec):
            tau=spec["nf"]*spec["r"]*1e-9
            return f"{spec['r']} Ω / {spec['nf']} nF。τ = {tau*1e3:.5g} ms，截止频率 {1/(2*math.pi*tau):.5g} Hz。"
        names=["按题值设计低通","改变电容作对照"]
        risk="实际测量还要考虑信号源内阻、探头和元件容差。"
    else:
        compare["load"]=0 if d["load"] else 10000
        def describe(spec):
            from .fixture import sweep
            load=f"{spec['load']} Ω" if spec["load"] else "不接"
            return f"{spec['mv']/1000:g} V，上臂 {spec['top']} Ω、下臂 {spec['bottom']} Ω，负载{load}。输出 {sweep(spec)['vout']:.5g} V。"
        names=["按题值设计分压","空载对照" if d["load"] else "10 kΩ 负载对照"]
        risk="高阻测量，负载接下臂两端。分压点不能作为稳压电源。"
    return [dict(name=names[i],level="入门" if not i else "进阶",spec=s,detail=describe(s),risk=risk)
            for i,s in enumerate([d,compare])]


def board_options(brief,known):
    """An offline prefilter for explicit digital interfaces. No project names or fabricated bills."""
    goal,eq=brief["goal"],brief["equipment"]
    patterns={"uno":r"\bUNO\s*R3|UNO\s*R3|ATmega328P","mega":r"MEGA\s*2560",
              "pico":r"RP2040|(?<![a-z])Pico(?!\s*(?:2|W|[a-z]))",
              "c3":r"ESP32[\s-]*C3[\s-]*DevKitM[\s-]*1","f103":r"(?:STM32)?F103(?:C[8B])?"}
    preferred=None
    for text in (goal,eq):
        if re.search(r"没有|暂缺|不含|暂时无|不使用|不要",text):continue
        items=[k for k,v in patterns.items() if re.search(v,text,re.I)]
        if len(items)==1:
            preferred=items[0]
            break
    if re.search("分压|低通|电阻网络|串联|并联|滤波板|接线板|转接板",goal):return []
    matching=re.search(r"(\d+)\s*(?:路|个|只|颗)\s*(?:独立|数字|无源|常开|机械|光电)*(?:输入|按钮|按键|触点|开关|限位|对射)",goal)
    voltage=re.search(r"(5|3\.3)\s*[vV伏]\s*(?:的)?\s*(?:逻辑|电平|数字输入|原生)",goal)
    knob=bool(re.search("电位器|旋钮|B10K",goal,re.I))
    if not (matching or voltage or preferred or knob or re.search("HX711|干接点|开集电极",goal,re.I)):
        return []
    if known and preferred in ("f103",None) and not (matching or voltage or knob):return []
    if not knob and not re.search("输入|按钮|按键|开关|触点|限位|对射|开集|HX711|接点",goal,re.I):
        return []
    if re.search(r"温度|湿度|电机|超声|语音|音频|联网|蓝牙|Wi[- ]?Fi|无线|摄像|串口|步进|屏幕触摸",goal,re.I):return []
    if not knob and re.search(r"模拟量|ADC",goal,re.I):return []
    req={}
    if matching:req["inputs"]=int(matching[1])
    elif knob and not re.search("按钮|按键|开关|触点|限位|对射|开集|接点",goal):req["inputs"]=0
    if preferred:req["prefer"]=preferred
    if voltage:req["voltage"]="5V" if voltage[1]=="5" else "3V3"
    lights=re.search(r"(\d+)\s*(?:路|个|只|颗|盏)\s*(?:LED|指示灯|灯)",goal,re.I)
    if lights:req["leds"]=int(lights[1])
    for k,pat in (("pot","电位器|旋钮|B10K"),("hx711","HX711"),("servo","舵机"),("oled","OLED|SSD1306"),("swd",r"必须.*ST[- ]?Link")):
        if re.search(pat,goal,re.I) and not re.search("(?:不接|不用|无需|不要)(?:"+pat+")",goal,re.I):
            req[k]=True
    options=[]
    for row in compare(req):
        if row["conflicts"]:continue
        b=BOARDS[row["target"]]
        cost=f"主控约 ¥{b.price[0]}–{b.price[1]}，完整材料待规划"
        reason=("优先复用已有器材。 " if preferred==b.key else "")+b.fit
        options.append(dict(name=b.short+(" 旋钮采样方案" if knob else " 数字接口方案"),level=brief["level"],estimate=cost,
            detail=b.tool+" · "+b.volts+"。按已识别的接口筛选，完整需求和预算需经方案设计复核。",
            risk=b.boundary,**resolve(b.key,req,reason)))
        if len(options)>=2:break
    if len(options)<2:
        more=[dict(name="分模块评估",target="study",level=brief["level"],estimate="待核价",
                  detail="保留原始需求，核对供电、通道和未支持的外设。",risk="先评估，不能自动生成完整固件。"),
              dict(name="扩展主控与驱动",target="study",level=brief["level"],estimate="选型后核价",
                  detail="用对话研究其它主控、工具链和独立验证方案。",risk="需要开发并验收新的适配器。")]
        options.extend(more[:2-len(options)])
    return options


def local_options(brief):
    check_brief(brief)
    keys=choices_for(brief["goal"],brief["level"])
    digital=board_options(brief,keys)
    if digital:return digital
    if re.search("电阻网络|串联|并联",brief["goal"]) and not keys:
        try:answer=solve(brief["goal"])
        except ValueError:answer=None
        if answer and answer.network:
            if answer.circuit:keys=["divider","loaded"]
            else:
                from .resistive import studies
                return studies(answer)
    options=circuit_choices(brief["goal"],[catalogue(key) for key in keys])
    if keys and keys[0] in ("001","002"):
        options=options[:1]+[dict(name="先验证核心模块",level="进阶",target="f103",estimate="按模块核价",
                detail="建独立 F103 子工程。先在台架验证一组输入与故障条件，再扩展至完整系统。",
                risk="需要结合实际器件与 Codex 补齐电路和夹具，不会直接生成整机。")]
    if not options:
        options=[dict(name="分模块可行性验证",target="study",level="入门",estimate="选型后核价",
                  detail="先整理输入、输出、供电和接口，分解最小实验。可接入自选平台及图纸。",
                  risk="需求超出内置模型，需通过工程对话继续选型和验证。"),
                 dict(name="主控与工具评估",target="study",level="进阶",estimate="板卡及外设待核价",
                  detail="比较候选主控的电平、通道、专用外设和开发工具。可请 Codex 先做可行性分析。",
                  risk="当前不能确认所需驱动或测试模型，不自动生成替代固件。")]
    return [estimates(o,brief) for o in options]


def interpret(items,brief):
    check_brief(brief)
    if not isinstance(items,list) or not 2<=len(items)<=3:raise ValueError("需要 2–3 个可比较方向。")
    results=[]
    for o in items:
        if not isinstance(o,dict):raise ValueError("方案必须是对象")
        if sum(k in o for k in ("recipe","spec","target"))>1:
            raise ValueError("一个方案只能给一个 recipe、spec 或 target，不能混用。")
        if "recipe" in o:
            option=catalogue(o["recipe"])
        else:
            option={}
            for k in ("name","level","detail","risk"):
                if not isinstance(o.get(k),str) or not 0<len(o[k])<800:raise ValueError("方案缺少 "+k)
                option[k]=o[k]
            if option["level"] not in LEVELS:raise ValueError("未知难度")
            if "spec" in o:option["spec"]=validate(o["spec"])
            elif o.get("target")=="study":
                option.update(target="study",estimate=str(o.get("estimate","待核价"))[:80])
            elif o.get("target") in (*BOARDS,"auto"):
                option.update(resolve(o["target"],o.get("needs"),o.get("reason","")))
                option["estimate"]=str(o.get("estimate","待核价"))[:80]
            else:raise ValueError("请选择明确的 target 或提供 spec")
        results.append(estimates(option,brief))
    if len({o["name"] for o in results})!=len(items):raise ValueError("请提供不同的参考方向")
    return results


def auto_reason(data,original):
    """Return why a one-shot, UI-authorized first choice needs manual review."""
    if data.get("project") or data.get("mode")!="project":
        return "当前对话不适合自动建工程。"
    current=data.get("brief",{})
    try:
        check_brief(current)
        if original.get("budget") and budget_limit(original["budget"])!=budget_limit(current["budget"]):
            return "预算在讨论中发生变化，请先核对方案。"
        if original.get("level") and original["level"]!=current.get("level"):
            return "难度在讨论中发生变化，请先核对方案。"
        choices=data.get("choices",[])
        if not 2<=len(choices)<=3:return "尚未收到完整的方案比较。"
        first=choices[0]
        if first.get("target") not in BOARDS:
            return "首选方案不属于已支持的开放式主控，请查看方案卡片。"
        b=BOARDS[first["target"]]
        resolve(b.key,first.get("needs",{}))
        if not first.get("reason"):return "尚未取得选型理由。"
        gaps=missing_tools(b)
        if gaps:return b.name+" 缺少 "+"、".join(gaps)+"。点板卡补齐后可从原方案继续团队开发。"
        if first.get("alert") and "超" in first["alert"]:return "首选可能超出预算，请先核对方案。"
    except (TypeError,ValueError,KeyError,AttributeError,OSError) as exc:
        return "自动开发已保留需求。"+str(exc)[:160]
    return ""


class Conversation:
    """Bounded, private, resumable. The planning tools cannot select a direction."""
    def __init__(self,home=HOME,key=None):
        self.home=ensure_home(Path(home))
        if key is not None and not re.fullmatch("[0-9a-f]{32}",key):raise ValueError("会话标识无效")
        self.key=key or uuid.uuid4().hex
        self.file=self.home/"sessions"/(self.key+".json")
        self.data=read_json(self.file,dict(key=self.key,mode="auto",messages=[],brief={},choices=[],at=stamp()))
        if not isinstance(self.data,dict) or self.data.get("key")!=self.key:raise ValueError("会话已损坏，原件已保留。")

    def save(self):
        self.data["at"]=stamp()
        save_json(self.file,self.data)

    def message(self,role,text):
        self.data["messages"].append({"role":role,"text":text[:60000]})
        self.save()

    def fields(self,values):
        if not isinstance(values,dict):raise ValueError("需求须为 JSON 对象")
        checked={}
        for key,value in values.items():
            if key not in FIELDS or not isinstance(value,str) or len(value)>3000:raise ValueError("无效的需求字段 "+key)
            if value.strip():checked[key]=value.strip()
        if "level" in checked and checked["level"] not in LEVELS:raise ValueError("请选择入门、进阶或挑战")
        if "budget" in checked:budget_limit(checked["budget"])
        if any(self.data["brief"].get(k)!=v for k,v in checked.items()):self.data["choices"]=[]
        self.data["brief"].update(checked)
        self.data["mode"]="project"
        self.save()

    def receive(self,text,mode="auto"):
        if self.data.get("project"):raise ValueError("这次决策已关联工程，请打开工程继续对话，或新建对话。")
        text=text.strip()
        if not text or len(text)>8000:raise ValueError("请输入 1–8000 字的需求。")
        if mode not in ("quick","project","auto"):raise ValueError("请选择工作模式")
        self.message("我",text)
        self.data.pop("answer",None)
        self.data.pop("adaptation",None)
        if mode=="auto":mode=self.data["mode"] if self.data["mode"]=="project" else classify(text)
        self.data["mode"]=mode
        if mode=="project":
            props=infer(text)
            if not self.data["brief"].get("goal"):props["goal"]=text[:3000]
            if not props:
                missing=[k for k in FIELDS if not self.data["brief"].get(k)]
                if len(missing)==1 and missing[0] in ("budget","equipment"):props[missing[0]]=text
            self.fields(props)
        else:
            self.data["choices"]=[]
            self.save()

    def quick(self,text):
        result=solve(text)
        if result:
            self.data["answer"]=result.data()
            return result.markdown()
        result=search_parts(text)
        if result and re.search("哪|引脚|用法|查|资料|怎么接|供电|型号|手册|接线|参数",text):
            return "### 本地资料 · 核对实物版本\n\n"+"\n\n".join(
                f"**{k}**　{v['voltage']}\n\n{v['pins']}　{v['note']}\n\n{v.get('url','')}" for k,v in list(result.items())[:3])
        return "这道题需要更多上下文。可补上阻值、电压、电流或器件全名，或点「请 Codex 分析」继续当前问题。"

    def compare(self):
        self.data["choices"]=local_options(self.data["brief"])
        self.save()
        return "已按现有器材与预算估算。请对比效果、费用和限制，选定后再生成工程。"

    def local(self):
        messages=self.data["messages"]
        text=next(x["text"] for x in reversed(messages) if x["role"]=="我")
        try:
            if self.data["mode"]=="project":
                missing=[v for k,v in FIELDS.items() if not self.data["brief"].get(k)]
                reply=("为了比较不同做法，还需要了解"+"、".join(missing)+"。可继续描述，或直接在下方补齐。" if missing else self.compare())
            else:reply=self.quick(text)
        except (ValueError,ArithmeticError) as exc:reply=str(exc)
        self.message("本地助手",reply)
        return reply

    def tool(self,args):
        action=args.get("action")
        content=args.get("content","")
        if not isinstance(content,str) or len(content)>50000:raise ValueError("请输入有效的文字或 JSON。")
        if action=="context":return json.dumps({k:self.data[k] for k in ("mode","brief")},ensure_ascii=False)
        if action=="boards":
            return json.dumps(compare(json.loads(content) if content.strip() else {}),ensure_ascii=False)
        if action=="catalog":return json.dumps(LIBRARY,ensure_ascii=False)
        if action=="schema":return SCHEMA
        if action=="parts":return json.dumps(search_parts(args.get("name","")),ensure_ascii=False)[:16000]
        if action=="calculate":
            answer=solve(content)
            if not answer:raise ValueError("本地计算器不能确认该题型，请列明假设并手工复算。")
            if self.data["mode"]=="quick":
                self.data["answer"]=answer.data()
                self.save()
            return answer.markdown()
        if action in ("brief","propose","adapt") and self.data.get("mode")=="quick":
            raise ValueError("局部问题不自动进入工程，请在当前对话解答。")
        if action=="adapt":
            if not 4<=len(content.strip())<=800:raise ValueError("请简述需要适配的器件。")
            self.data.update(adaptation=content.strip(),mode="project",choices=[])
            self.save()
            return "已生成联网适配入口。请简要说明验证边界，并结束本轮。"
        if action=="brief":
            self.fields(json.loads(content))
            return self.tool({"action":"context"})
        if action=="propose":
            self.data.pop("adaptation",None)
            self.data["choices"]=interpret(json.loads(content),self.data["brief"])
            self.save()
            return str([(x["name"],x["estimate"],x.get("alert","")) for x in self.data["choices"]])+"。方案卡片已展示，回复只需一句推荐理由，停止工具调用。"
        raise ValueError("此阶段仅允许讨论、计算和提出方案。")

    def ask_ai(self,bot,model,notify,attachment=None):
        last=next(m["text"] for m in reversed(self.data["messages"]) if m["role"]=="我")
        context=self.tool({"action":"context"})
        previous="\n".join(m["role"]+"  "+m["text"] for m in self.data["messages"][-15:])[-9000:]
        prompt=f"当前模式和约束 {context}\n最近会话资料\n{previous}\n本轮需求\n{last}"
        def deliver(args):
            result=self.tool(args)
            if args.get("action")=="propose":notify("proposal","")
            return result
        instructions=PROMPT
        if self.data["mode"]=="project":
            instructions+="\n本机驱动目录及离线依赖探测（未证明板卡已连接或可运行）\n"+board_catalog()
        result=bot.chat(self.file,model,prompt,"",attachment,deliver,notify,schema=TOOL,instructions=instructions,
                        effort="low" if self.data.get("mode")=="project" else None)
        self.message("Codex",result)
        return result


def search_parts(query):
    parts=get_parts()
    if not query.strip():return parts
    clean=lambda text:re.sub(r"[^\w\u4e00-\u9fff]","",text).casefold()
    q=clean(query)
    def match(name):
        model=clean(name.split()[0])
        return bool(q) and (q in clean(name) or len(model)>2 and model in q or
                             any(len(x)>=4 and x in q for x in re.findall(r"[a-z]+\d+[a-z\d]*",name.lower())))
    return {k:v for k,v in parts.items() if match(k) or (v.get("type","").startswith("主控") and any(
        model in q for model in re.findall(r"(?:atmega\d+p?|rp2040|esp32c3|uno[r]?3|mega2560|pico)",clean(k))))}
