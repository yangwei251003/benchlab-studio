"""Declarative, board-bound I/O instruments. Only a project owns its behaviour."""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from .fsops import replace_file
import json
import re
import tempfile

from .assembly import Model, TYPES, cost, ident, validate_prices
from .circuit import Circuit, ST_URL, STLINK_URL
from .config import BASE
from .hardware import stamp
from .workspace import read_json
from .targets import F103, bind, profile, project_board

PINS, LEDS = F103.pins, F103.lamps
LAMP_COLORS = {"red":("红色","#e75444"), "green":("绿色","#159e69"), "yellow":("黄色","#e59f1d")}
KINDS = {"button":"常开按键","limit":"限位开关","contact":"无源触点","beam":"光电对射","oc":"开集电极"}
BEAM = "https://learn.adafruit.com/ir-breakbeam-sensors/arduino"
SERVO = "https://www.pololu.com/product/2818"
HX711 = "https://cdn.sparkfun.com/datasheets/Sensors/ForceFlex/hx711_english.pdf"
DISPLAY = "https://www.waveshare.com/wiki/0.96inch_OLED_Module"
FIXED = ("board.json","assembly.json","prices.json","bom.csv","firmware/io.h","firmware/main.c",
         "装配与验收.md","io.json")
RESERVED = {"GND","USB","SDA","SCL","VCC","SWDIO","SWCLK","PWM","ACT","HOST",
            "EXT5","ACT5","PANEL","POWER","LINK","DISPLAY","BUS","AUX","CAP","FUSE","STOP","KEYBOARD"}
GUIDE = """工作台支持用 io_plan 规划开放式 STM32F103C8/CB 仪器。只用于本次选定功能确实能由这些器件实现的项目。自己设计控制逻辑和验收场景，禁止用模板代替其他目标。
io_plan 的 content 填一个 JSON 对象，格式示意 {"inputs":[{"id":"START","label":"启动","kind":"button","ms":30}],"leds":[{"id":"L1","label":"工作"}],"servo":null,"oled":false,"materials":[["底板","绝缘底板",1,4,10]]}。不要把示意直接当项目。id 为 1–10 个大写字母或数字或下划线，字母开头且全局唯一，label 为 1–9 字短名。输入 1–12 个，kind 为 button 常开按键、limit 常开限位、contact 无源触点、beam 对射传感器、oc 开集电极模块。光电发射端外接 5V，接收端 3.3V，必须开集电极，默认动作拉低，若实物动作时为高才填 active 为 high。ms 表示稳定滤波时间，10–500 的 10 整数倍，默认 30。每个输入可选 pin，通常省略让工具分配。leds 可有 0–4 个，servo 可为 null 或 {"id":"AXIS","label":"位置舵机"} 一路 FS90 类位置舵机，独立 5V，PA0/TIM2 50Hz。oled 为布尔，true 时使用 3.3V 128x64 SSD1306 0x3C，PB6/PB7。至少一种输出。materials 只放自动材料之外的结构件、模型、耗材等 [名称,规格,数量,最低单价,最高单价]，不能自行重复主控、传感器、丝印、电源、舵机、按键、LED 及限流、上拉、SWD、OLED、装配板和线材等。可选 layout 放俯视布置，见 io_help。执行成功会自动生成两版图纸、BOM、价格、固件驱动和装配指南，原库不变。修改后运行 verify。
可选 raw_inputs 为 true 时 io_raw() 只读返回本拍同一次采样的未滤波激活掩码（已校正极性），适合开机前置条件和毛刺诊断。in 仍为滤波后的常规逻辑输入。io_plan 后 read firmware/io.h，write firmware/logic.c 实现 void control(uint32_t now, uint32_t in, Output *out)，不要自己写 main.c。now 毫秒从 0 开始，每 10 ms 调用，in 为经极性和滤波处理的逻辑掩码，置位表示检测到。输出每拍清零，显式设置。只能在此应用层写逻辑。用 static 保存上拍状态。无操作系统，不许动态分配或延时。不可忽略初始滤波窗口。必须用 write 写 scenarios.json 并 verify 运行真实 ARM 二进制，失败据诊断修改。没有自动物理验收。
scenarios.json 是数组，每项 {"name":"单独场景名","steps":[[100,"",{"value":0}],[200,"START",{"leds":"L1"}]]}。各场景均从复位独立运行，每步 [持续毫秒,"完整激活的输入 ID 用空格分隔，无输入填空串",期望对象]。未列出的输入全部释放，ms 为 10 的正整数倍。期望是该步最后一帧，允许 {} 做中间过渡，键任选 state 和 value 为非负整数、servo 为微秒数或 0、leds 为完整亮灯 ID 串、text 为本帧 OLED 缓冲中应包含的非空大写子串。always 可嵌在期望对象内，对整个时间段逐帧检查相同格式的属性。可选 "offline":true 仅用于 OLED 掉线场景。至少两种场景且每个场景有断言，必须覆盖每个输入的激活与释放、所有已配置输出，主动检验边界和故障。不要靠删除失败测试或松弛预期冒充通过。"""
BRIDGE_GUIDE = """可选 hx711 是一个四线全桥对象，含 label 短名、spec 具体传感器规格、price 仅传感器的 [最低价,最高价]。HX711、全桥和时钟下拉自动纳入 BOM。单电源 3.3 V，PB10 DOUT / PB11 PD_SCK，A 通道 128 倍，10 SPS，预留合计 20 mA。CELL 可参与 layout。io_fresh() 仅新样本当拍为 1，io_adc() 为最后一次有符号原码，初值 0。此时场景每步必须加第 4 项原码整数 -8388608..8388607 或 null 无数据就绪。每场景仅在绝对 now=400,500,600... ms（0 开始，左闭右开）取所在步的样本。中断用 null，恢复时仍按整百毫秒。标定型仪表为 hx711 加 scale 对象 {"unit":"计量单位","capacity":额定量程,"mv_v":灵敏度mV/V数值,"reference":正参考量,"min":最小跨度原码,"max":最大跨度原码}。正向接线、激励等于AVDD时，参考跨度约为 2147483.648 × mv_v × reference / capacity，需纳入允许窗口；窗口含两端。程序必须用 IO_REF_MIN、IO_REF_MAX 验证跨度。模拟值可取窗口内便于手算的整数，与实测分开。实测另验激励、极性、量程、噪声、漂移与断线。"""
GUIDE+="\n每个 LED 可选 color=red/green/yellow，须与实际灯色一致，默认红色。绿灯用低正向压降型。\n"+BRIDGE_GUIDE


def pot_guide(b):
    if not b.knob:return "当前板没有电位器驱动，不要指定 pot。"
    return (f'可选 pot={{"label":"旋钮"}} 为 1 个同电源 B10K 线性电位器。固定 ID 为 POT，layout 也用 POT，'
            f'脚位 {b.knob}。不要再写进 inputs 或 materials。可仅用旋钮并令 inputs=[]，'
            f'若有数字输入最多 {b.digital_limit(pot=True)} 路。每 10 ms 采样，io_adc() 返回同拍无符号码 0..{b.adc_max}，'
            'IO_ADC_MAX 为满量程，不用 io_fresh()。选配旋钮后每个场景每步必须加第 4 项整数原码，'
            '这一步每拍保持同值，不可用 null。旋钮从逆时针端到顺时针端读数增加。明确端点、边界、滞回和舍入。'
            '实物需复核噪声、方向和量程。不能由原码推断断线。')


def helper(b):
    from .targets import limits
    if b.legacy:return GUIDE+"\n"+DETAIL
    base=GUIDE.split(BRIDGE_GUIDE)[0]
    base=(base.replace("STM32F103C8/CB",b.name).replace("1–12",f"1–{b.maximum}")
          .replace("0–4 个",f"0–{len(b.lamps)} 个").replace("接收端 3.3V","接收端 "+b.volts).replace("PA0/TIM2",b.pwm)
          .replace("3.3V 128x64 SSD1306 0x3C，PB6/PB7",b.oled+"，"+b.scl+"/"+b.sda)
          .replace("运行真实 ARM 二进制","在目标固件中执行周期逻辑"))
    return limits(b)+"\n"+base+"\n"+pot_guide(b)+"\n"+DETAIL.replace("开机约 80 ms 后才开始初始化","启动首拍开始尝试初始化")


def lamp_color(light):
    return LAMP_COLORS[light.get("color","red")][1]


def bridge_counts(x):
    """Nominal code change at the reference load, ratiometric excitation and A/128."""
    if not isinstance(x,dict) or set(x)!={"unit","capacity","mv_v","reference","min","max"}:
        raise ValueError("scale 请填 unit、capacity、mv_v、reference 和参考跨度允许的 min、max 原码。")
    unit=_label(x["unit"],6,"标定单位")
    for k in ("capacity","mv_v","reference"):
        if type(x[k]) not in (float,int) or not 1e-6<=x[k]<=1e9:raise ValueError("正数超出范围 "+k)
    if x["reference"]>x["capacity"]:raise ValueError("标定参考量不可超过额定量程。")
    full=(1<<24)*128*x["mv_v"]/1000
    if full>=1<<23:raise ValueError("额定差分输入达到或超出 A/128 输入范围，请改选量程和灵敏度。")
    ref=round(full*x["reference"]/x["capacity"])
    lo=_integer(x["min"],1,8388607,"标定跨度下限")
    hi=_integer(x["max"],lo,8388607,"标定跨度上限")
    if not lo<=ref<=hi:
        raise ValueError(f"参考量 {x['reference']} {unit} 的理论变化约 {ref} 码，落在标定窗口 {lo}–{hi} 之外。请按桥路规格修订窗口、规则与示例。")
    return ref
DETAIL = """可选 layout 为 {"width":600,"height":400,"nodes":[["ID",X,Y],...],"zones":[["名称",X,Y,宽,高],...],"paths":[[X1,Y1,X2,Y2],...]}。单位毫米，左上为零，宽 150–1500 高 120–1200。nodes 把输入、LED 和舵机按真实作用放到场景中，建议给全部编号，每个一次，允许空缺自动排在下方。zones 和 paths 可省略，分别描绘功能区和参考直线，均是布局示意，不能当制造尺寸。states 可选，示例 {"0":"待机","1":"工作"}，0–255。期望还支持 online 为布尔，表示 OLED 上一次传输有应答，开机约 80 ms 后才开始初始化，至少一个在线场景时长需 ≥730 ms。text 检查一行内逻辑文字。IN_ 位在连续 ms/10 个采样后翻转。场景合计 ≤360 秒，单个 ≤90 秒。io_plan 支持先 name=dry 只核对预算和接口。再次配置会保留原 logic.c 和场景，须复核名称与程序。除需求数据、说明文档和 logic.c 外不要改动自动生成的引脚、驱动和材料。"""


def _integer(x,lo,hi,what):
    if type(x) is not int or not lo<=x<=hi:
        raise ValueError(f"{what} 须为 {lo}–{hi} 的整数。")
    return x


def _label(x,n,field):
    if not isinstance(x,str) or not 1<=len(x)<=n or not re.fullmatch(r"[\w\u4e00-\u9fff][^<>\x00-\x1f|`]*",x):
        raise ValueError(f"{field} 限 1–{n} 个字符，必须以文字或数字开头。")
    return x


def _layout(raw,keys):
    if not isinstance(raw,dict) or set(raw)-{"width","height","nodes","zones","paths"}:
        raise ValueError("layout 只支持 width、height、nodes、zones 和 paths。")
    w=_integer(raw.get("width"),150,1500,"布置宽度")
    h=_integer(raw.get("height"),120,1200,"布置高度")
    if not .7<=w/h<=3:raise ValueError("请使用接近横向的布置图，长宽比 0.7–3。")
    seen=set()
    for k,count in (("nodes",3),("zones",5),("paths",4)):
        rows=raw.get(k,[])
        if not isinstance(rows,list) or len(rows)>26:raise ValueError(f"{k} 应为不超过 26 项的数组。")
        for row in rows:
            if not isinstance(row,list) or len(row)!=count:raise ValueError(f"layout.{k} 每行应有 {count} 项。")
            if k=="nodes":
                if not isinstance(row[0],str) or row[0] not in keys or row[0] in seen:
                    raise ValueError("布置图中的编号不存在或重复 "+str(row[0])[:30])
                seen.add(row[0])
            if k=="zones":_label(row[0],14,"区域名称")
            xy=row if k=="paths" else row[1:]
            for i,x in enumerate(xy):_integer(x,0,h if i%2 else w,k+" 坐标")
            if k=="zones" and (xy[0]+xy[2]>w or xy[1]+xy[3]>h or min(xy[2:])<5):
                raise ValueError("区域超出布置图或尺寸过小。")
    return raw


def normalize(src):
    if not isinstance(src,dict) or set(src)-{"version","type","inputs","leds","servo","oled","materials","layout","states","hx711","pot","raw_inputs","target"}:
        raise ValueError("需要 I/O 对象，请用 io_help 核对字段。")
    version=src.get("version",2 if src.get("oled") else 1)
    if type(version)!=int or version not in (1,2) or src.get("type","io")!="io":
        raise ValueError("不支持的 I/O 定义。")
    spec=dict(type="io",version=version)
    b=profile(src)
    if not b.legacy:
        spec["target"]=b.key
    if "raw_inputs" in src:
        if type(src["raw_inputs"])!=bool:raise ValueError("raw_inputs 必须为布尔值。")
        spec["raw_inputs"]=src["raw_inputs"]
    seen=set()
    adc=src.get("hx711")
    if adc is not None:
        if not b.bridge:raise ValueError(b.name+" 尚无 HX711 驱动，不能代用。请重新选型。")
        if not isinstance(adc,dict) or set(adc)-{"scale"}!={"label","spec","price"}:
            raise ValueError("hx711 需要四线全桥的 label、spec 和 price 数组 [最低价,最高价]。")
        _label(adc["label"],9,"全桥短名");_label(adc["spec"],70,"全桥规格")
        price=adc["price"]
        if (not isinstance(price,list) or len(price)!=2 or
            any(type(x) not in (float,int) or not 0<=x<=9999 or round(x,2)!=x for x in price)
            or price[0]>price[1]):
            raise ValueError("请给出全桥传感器的预估单价区间。")
        if "scale" in adc:bridge_counts(adc["scale"])
        spec["hx711"]=adc
    pot=src.get("pot")
    if pot is not None:
        if not b.knob:raise ValueError(b.name+" 没有开放旋钮采样驱动。请重新选型。")
        if not isinstance(pot,dict) or set(pot)-{"pin"}!={"label"} or pot.get("pin",b.knob)!=b.knob:
            raise ValueError(f"pot 需要 label，固定使用 {b.knob}。")
        spec["pot"]=dict(label=_label(pot["label"],9,"旋钮短名"),pin=b.knob)
    def item(x,*,sense=False,lamp=False):
        fields={"id","label","pin"}|({"kind","ms","active"} if sense else set())
        if lamp:fields.add("color")
        if not isinstance(x,dict) or set(x)-fields:raise ValueError("通道需要 id 和 label，输入另有 kind、ms、active 和可选 pin。")
        key=x.get("id")
        if (not isinstance(key,str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,9}",key) or key in seen or
                key in RESERVED or key in (*b.pins,*b.lamps,b.pwm,b.scl,b.sda) or
                (pot and key in {"POT","AIN","WIPER","APROTECT",b.knob}) or
                (adc and key in {"HX711","CELL","DOUT","PD_SCK","CLKPD","EXCP","EXCN","SIGP","SIGN"}) or re.fullmatch("P[ABC][0-9]+|LAMP[0-9]+",key)):
            raise ValueError("通道 ID 重复、保留或格式错误 "+str(key)[:18])
        seen.add(key)
        return dict(id=key,label=_label(x.get("label"),9,key+" 名称"))
    rows=src.get("inputs")
    minimum=0 if pot else 1
    if not isinstance(rows,list) or not minimum<=len(rows)<=b.maximum:raise ValueError(f"{b.name} 需要 {minimum}–{b.maximum} 路独立数字输入。")
    taken={"PB10","PB11"} if adc else set()
    if pot:
        taken.add(b.knob)
        if len(rows)>b.digital_limit(pot=True):raise ValueError(f"旋钮占用 {b.knob}，最多 {b.digital_limit(pot=True)} 路数字输入。")
    if src.get("servo") is not None and b.pwm in b.pins:
        taken.add(b.pwm)
        if len(rows)>=len(b.pins):
            raise ValueError(f"舵机占用 {b.pwm}，此时仅支持 {len(b.pins)-1} 路输入。")
    for x in rows:
        if isinstance(x,dict) and x.get("pin") is not None:
            a=x["pin"]
            if pot and a==b.knob:raise ValueError(b.knob+" 已分配给旋钮。")
            if adc and a in ("PB10","PB11"):raise ValueError("PB10 / PB11 已分配给 HX711。")
            if a not in b.pins or a in taken:raise ValueError("输入脚重复或不在安全范围 "+", ".join(b.pins))
            taken.add(a)
    free=iter(k for k in b.pins if k not in taken)
    spec["inputs"]=[]
    for x in rows:
        port=item(x,sense=True)
        k=x.get("kind")
        if not isinstance(k,str) or k not in KINDS:raise ValueError("未知输入类型。请用 button、limit、contact、beam 或 oc。")
        ms=_integer(x.get("ms",30),10,500,"滤波时间")
        if ms%10:raise ValueError("滤波时间须为 10 ms 整数倍。")
        active=x.get("active","low")
        if active not in ("low","high") or (active=="high" and k not in ("beam","oc")):
            raise ValueError("干接点只支持闭合接地，光电和开集电极支持 active 为 low 或 high。")
        port.update(kind=k,pin=x.get("pin") or next(free),ms=ms,active=active)
        spec["inputs"].append(port)
    leds=src.get("leds",[])
    if not isinstance(leds,list) or len(leds)>len(b.lamps):raise ValueError(f"leds 应为 0–{len(b.lamps)} 项数组。")
    spec["leds"]=[]
    for i,x in enumerate(leds):
        light=item(x,lamp=True)
        if "color" in x:
            tone=x["color"]
            if not isinstance(tone,str) or tone not in LAMP_COLORS:raise ValueError("LED color 可用 red、green 或 yellow。")
            light["color"]=tone
        if x.get("pin",b.lamps[i])!=b.lamps[i]:raise ValueError("LED 由系统分配引脚，依次 "+", ".join(b.lamps))
        spec["leds"].append(dict(light,pin=b.lamps[i]))
    servo=src.get("servo")
    if servo is not None:
        actuator=item(servo)
        if servo.get("pin",b.pwm)!=b.pwm:raise ValueError("舵机固定使用 "+b.pwm+"。")
        servo=dict(actuator,pin=b.pwm)
    spec["servo"]=servo
    spec["oled"]=src.get("oled",False)
    if type(spec["oled"]) is not bool or not (servo or leds or spec["oled"]):
        raise ValueError("oled 必须是布尔值。还需要舵机、LED 或 OLED 中至少一种输出。")
    spec["materials"]=src.get("materials",[])
    if not isinstance(spec["materials"],list) or len(spec["materials"])>24:raise ValueError("补充材料不能超过 24 项。")
    for r in spec["materials"]:
        if not isinstance(r,list) or len(r)!=5:raise ValueError("每行请写 [名称,规格,数量,单价下限,单价上限]。")
        _label(r[0],20,"材料名");_label(r[1],70,"规格");_integer(r[2],1,100,"数量")
        if any(type(x) not in (int,float) or not 0<=x<=9999 or round(x,2)!=x for x in r[3:]) or r[3]>r[4]:
            raise ValueError("补充材料单价范围错误。")
    if src.get("layout") is not None:spec["layout"]=_layout(src["layout"],seen|({"CELL"} if adc else set())|({"POT"} if pot else set()))
    if "states" in src:
        states=src["states"]
        if not isinstance(states,dict) or len(states)>64:raise ValueError("states 应为状态编号到名称的对象。")
        for k,v in states.items():
            if not isinstance(k,str) or not re.fullmatch("0|[1-9][0-9]{0,2}",k) or int(k)>255:raise ValueError("状态须为 0–255。")
            _label(v,16,"状态名称")
        spec["states"]=states
    from .selection import allocation
    columns=allocation(b,dict(inputs=len(rows),leds=len(leds),oled=spec["oled"],
                              servo=bool(servo),hx711=bool(adc),pot=bool(pot)))["columns"]
    if columns>63:raise ValueError(f"载板需要 {columns} 列，超出 63 列，请减少通道或拆分模块。")
    if logic_ma(spec)>100:raise ValueError("逻辑电流预留超过 100 mA，请减少外设或分板。")
    return spec


def logic_ma(spec):
    extra=int(bool(spec.get("pot")))
    if profile(spec).rail=="5V":
        return extra+40*int(spec["oled"])+sum(6 if x["kind"] in ("beam","oc") else 3 for x in spec["inputs"])+4*len(spec["leds"])
    return extra+(20 if spec.get("hx711") else 0)+(30 if spec["oled"] else 0)+sum(6 if x["kind"] in ("beam","oc") else 2 for x in spec["inputs"])+3*len(spec["leds"])


def external(spec):
    return bool(spec["servo"] or any(i["kind"]=="beam" for i in spec["inputs"]))


def aux_ma(spec):
    return (1200 if spec["servo"] else 0)+20*sum(i["kind"]=="beam" for i in spec["inputs"])


class Backplane(Circuit):
    """Signal carrier with top 3V3 and bottom GND; motor and TX power bypass it."""
    def __init__(self,src):
        from collections import defaultdict
        d=self.spec=normalize(src)
        self.board={"size":[],"parts":{},"tracks":[],"silk":[]}
        self.assembly={"version":2,"kind":"generic","cols":30,"modules":{},"pads":{},"leads":[]}
        self.modules=self.assembly["modules"]
        self.prices=[]
        self.groups=defaultdict(list)
        self.pins={}
        self.position=0
        self.target=b=profile(d)
        self.rail=b.rail
        self.bus={"GND":set(),self.rail:set()}
        self.module("panel","接线载板","逻辑信号转接与上拉","元件面 A–E 各列一组，PCB 逐焊盘对照。",
                    "只承载低压逻辑电源和信号。","断电，拆除全部外接模块，按图复核每一列和相邻网络。")
        if b.legacy:self.st_host(d)
        else:self.usb_host(b,d)
        self.position=2
        self.populate(d)

    def st_host(self,d):
        self.module("host","STM32F103","STM32F103C8/CB 最小系统板","8 MHz HSI，逻辑 3.3 V，板外独立引线。",
                    "按 10 ms 逻辑周期滤波、运算和更新输出。",f"先核实真实板型和 3V3 余量，至少预留 {logic_ma(d)} mA。",ST_URL)
        self.module("power","USB 逻辑电源","主控 USB 电源","仅接已确认具备稳压器的板载 USB。","为主控和小信号电路供电。",
                    "保留限流，先量 3V3，再逐个接入外设。")
        self.module("link","ST-Link","ST-Link SWD","PA13、PA14、GND、可选 VTref。","用于下载、运行及心跳核验。","只接确认是参考电压输入的 VTref。严禁接探针供电输出。",STLINK_URL)
        self.part("host","STM32F103C8T6","最小系统板 3.3 V 带 USB 稳压",1,12,32,note="核实板型、引脚与电源余量。")
        self.part("link","ST-Link","SWD 探针及连接线",1,15,65,note="估价占位，原厂价格可能更高。")
        self.part("power","逻辑 USB 供电","限流 5 V 电源及匹配 USB 线",1,6,16)
        self.header("H","GND","host:GND","主控地接逻辑地列。","供电")
        self.header("H","3V3","host:3V3",f"仅取主控逻辑 3.3 V，外设预留 {logic_ma(d)} mA，先确认板载稳压器实测余量。","供电")
    def usb_host(self,b,d):
        self.module("host",b.short,b.name+" · "+b.chip,b.clock+"，板上 "+b.volts+" 逻辑，接线按丝印。",
                    "按 10 ms 逻辑周期滤波、运算并更新输出。",f"核对板型，外设至少留出 {logic_ma(d)} mA。",b.source)
        self.module("power","USB 电源","主控 USB 供电与数据线","使用板载 USB 口，核实板卡原理图及限流。",
                    "单一逻辑电源与程序传输接口。","断开板外动力，先量 "+b.rail_pin+"，禁止向输出脚反向供电。")
        self.part("host",b.name,b.chip+" · "+b.volts+" 逻辑 带 USB",1,*b.price,
                  note="同规格开发板估算。核实芯片、排针、稳压和引导程序，原厂价格可能更高。",url=b.source)
        self.part("power","USB 数据线与供电","限流 5 V，匹配主控的 USB 数据线",1,6,16)
        self.header("H","GND","host:GND","主控地接逻辑地列。","供电")
        self.header("H",b.rail,"host:"+b.rail_pin,f"仅取板端 {b.volts}，外设留出 {logic_ma(d)} mA。不可接外部电源输出。","供电")

    def populate(self,d):
        if external(d):
            self.module("aux","外部 5V","独立限流 5 V 电源与并联分配端子","5V 母线与星点 GND。禁止接到 MCU 电源。",
                        "板外分配独立负载电流，回流不经过面包板。",f"估算预留 {aux_ma(d)} mA，测量压降、发热及负载峰值，核对额定值。")
            self.part("aux","外部电源与分线","稳压限流 5 V 2 A、正负分配端子及线束",1,16,34,
                      note="独立电流路径，星形接地。按实际分支数配端子并保护单支线。")
            self.port("X1","E1","GND","aux:GND","逻辑地只接电源星点一次，禁止经面包板回流驱动电流。","供电")
        for i,port in enumerate(d["inputs"]):self.input_channel(i,port)
        self.passives()
        for i,led in enumerate(d["leds"]):self.indicator(i,led)
        if d["servo"]:self.actuator(d["servo"])
        if d["oled"]:self.display()
        if d.get("hx711"):self.bridge(d["hx711"])
        if d.get("pot"):self.potentiometer(d["pot"])
        self.finish_buses()
        for pad,net,tip in (() if not self.target.legacy else (("GND","GND","主控地与调试地同参考。"),("PA13","SWDIO","调试数据。"),("PA14","SWCLK","调试时钟。"),
                            ("3V3","3V3","仅确认 VTref 是输入才接，供电脚悬空。"))):
            end="VTref 输入" if pad=="3V3" else net
            self.link(net,"host:"+pad,"link:"+end,tip,"调试",op="按需" if pad=="3V3" else "下载")
        self.link("USB","power:USB","host:USB","先断开执行器电源，核对逻辑与地，最后接主控 USB。","供电",op="最后供电")
        large=self.assembly["cols"]==63
        self.part("bread","面包板","830 孔 63 列" if large else "400 孔 30 列",1,9 if large else 5,22 if large else 14,"bb",
                  "以 A–E 同列连通为准，电源轨不使用。")
        self.part("pcb","PCB 打样","FR-4 单面布线 直插",1,8,35,"pcb","仅为逻辑载板，封装、方向和 DRC 待复核。","https://www.jlc.com/")
        self.part("wire","线束及焊接材料","跳线、热缩、焊锡、分线端子、单芯线",1,6,18,note="按接线清单逐端剪裁，PCB 外部引线可直接焊接。")
        self.part("shipping","运费预留","多店合并估算",1,0,12,url="")
        for i,r in enumerate(d["materials"]):self.part("extra"+str(i),*r,note="由工程选定，尺寸及最终价格以实物和询价为准。")
        validate_prices(self.prices)

    def header(self,ref,net,end,tip,group):
        col=len(self.assembly["pads"])+1
        self.port(ref+str(col),"A"+str(col),net,end,tip,group)
        self.bus[net].add(col)

    def input_channel(self,index,p):
        i=index+1
        low=p["active"]=="low"
        label,kind,net,pin=p["label"],p["kind"],p["id"],p["pin"]
        powered=kind in ("beam","oc")
        sense="低" if low else "高"
        tip=(f"只接 {self.target.volts} 兼容开集电极，先测两态。" if powered else "常开干接点，闭合接地。")+f"{sense}电平有效。"
        powered_tip="受光、遮挡和断线均须实测，遮掉相邻通道排除串扰。" if kind=="beam" else "核对动作极性、断线状态，确认回弹。"
        self.module(net,label,KINDS[kind]+" · "+label,pin+" / "+tip,
                    f"动作稳定 {p['ms']} ms 后向程序置位 IN_{net}。",powered_tip,BEAM if kind=="beam" else "")
        rkey="pr"+str(i)
        value="10k" if powered else "2k2"
        self.module(rkey,"R"+str(i)+" "+value,"输入上拉 "+value,"无极性，跨距 5.08 mm。",
                    f"从 {net} 上拉到 {self.rail}，开路默认高。",f"核对阻值，不能短接到 {self.rail}。")
        c=self.position+1
        self.port(f"H{c}","A"+str(c),net,"host:"+pin,f"{net} → {pin}，{sense}有效，稳定 {p['ms']} ms。")
        self.port(f"J{c}","E"+str(c),net,net+(":OUT" if powered else ":NO"),tip)
        self.port(f"J{c+1}","E"+str(c+1),"GND",net+(":RX-" if kind=="beam" else ":GND" if powered else ":COM"),"逻辑地接模块地或触点 COM。","公共地")
        self.mounted(rkey,f"R{i}",value,"C"+str(c),"C"+str(c+2),net,self.rail,f"装 {value} 上拉，横跨两列间距。裸引脚不碰中间接地孔。")
        self.bus[self.rail].add(c+2);self.bus["GND"].add(c+1)
        if powered:
            self.port(f"J{c+2}","E"+str(c+2),self.rail,net+(":RX+" if kind=="beam" else ":VCC"),
                      f"只接确认支持 {self.target.volts} 的接收端。复核最大耗流与逻辑电平。","供电")
        if kind=="beam":
            self.link("GND",net+":TX-","aux:GND","发射端回流直接接分配端子负极，不穿过逻辑板。","板外")
            self.link("EXT5",net+":TX+","aux:5V","只接已确认支持 5 V 且有内部限流的对射发射器正极。","板外")
        self.position+=3

    def passives(self):
        counts=Counter(p["kind"] for p in self.spec["inputs"])
        data={"beam":("红外对射传感器","3 mm 参考 2167，5 V TX / 3.3 V RX，开集输出",6,15),
              "oc":("开集电极模块","3.3 V 供电，低电流开集信号",3,12),
              "limit":("限位微动开关","常开 两线 金触点 小信号用 带拨杆",1.5,6),
              "contact":("常开触点","无源常开 适配 3.3 V 小电流",1,5),
              "button":("常开瞬时按键","两线干接点",.5,3)}
        for k,n in counts.items():
            title,spec,lo,hi=data[k]
            spec=spec.replace("3.3 V",self.target.volts)
            check=("确认可在约 1.5 mA / 3.3 V 下可靠闭合。" if self.rail=="3V3"
                   else "确认可在约 2.3 mA / 5 V 下可靠闭合。")
            oc=("逐个确认引脚和输出不可上拉到 5 V。" if self.rail=="3V3" else
                "须为明确支持 5 V 供电和开集上拉的低电流接收模块。")
            self.part("key" if k=="button" else "in_"+k,title,spec,n,lo,hi,note=(
                "国内同规格对射套件的估价，非原厂报价。需核实极性、距离、耗流、集电极和限流。" if k=="beam" else
                check if k!="oc" else oc))
        a=counts["beam"]+counts["oc"]
        for n,value in ((a,"10 kΩ"),(sum(counts.values())-a,"2.2 kΩ")):
            if n:self.part("pull"+str(n)+value[0],"输入上拉电阻",value+" 1% 1/8W 轴向 5.08 mm",n,.05,.25)
        if self.spec["leds"]:
            n=len(self.spec["leds"])
            for tone,count in Counter(v.get("color","red") for v in self.spec["leds"]).items():
                name=LAMP_COLORS[tone][0]
                sku="led" if tone=="red" else "led"+tone
                self.part(sku,"指示灯","3 mm "+name+" LED"+(" 低压降型" if tone!="red" else ""),count,.2,1)
            self.part("lim","LED 限流电阻","1 kΩ 1% 1/8W 轴向 5.08 mm",n,.05,.25)

    def indicator(self,index,led):
        i=index+1
        c=self.position+1
        key=led["id"];ref="ledr"+str(i);pin=led["pin"];net="LAMP"+str(i)
        name=LAMP_COLORS[led.get("color","red")][0]
        self.module(key,led["label"],name+" LED "+str(i),f"{pin} 经 1 kΩ 到阳极，阴极至 GND。",
                    "高电平点亮，掩码 LED_"+key+"。","断电核对极性和 1 kΩ 串联限流。")
        self.module(ref,"RL"+str(i),"1 kΩ LED 串联限流","无极性，5.08 mm 跨距。","保护 "+key+" 和 "+pin+"。","不可用跳线代替。")
        self.port(f"H{c}","A"+str(c),key,"host:"+pin,pin+" 控制指示灯。")
        self.mounted(ref,"RL"+str(i),"1k",f"C{c}",f"C{c+2}",key,net,"串联 1 kΩ，不可短接。")
        self.mounted(key,"D"+str(i),"LED",f"E{c+2}",f"E{c+3}",net,"GND","阳极进第一孔，阴极接第二孔（地）。","安装")
        self.bus["GND"].add(c+3)
        self.position+=4

    def actuator(self,servo):
        key=servo["id"];c=self.position+1
        b=self.target
        method="PA0 / TIM2" if b.legacy else b.pwm
        self.module(key,servo["label"],"位置舵机 FS90","SIG、GND、V+；核对实物线序。",
                    f"接收 {method} 的 50 Hz 位置脉冲。0 表示停止发脉冲。","先卸连杆，断电校准机械范围。无脉冲不保证卸力。",SERVO)
        self.module("stop","动力断电","带过流保护的常断手动电源开关","IN 接限流源，OUT 到执行器。",
                    "在伸手可及处独立断开负载正极。","选额定直流开关，先断开，通电前核对电源极性与保护。")
        self.module("cap","储能电容","470 µF / 10 V 电解","正极接开关负载侧，负极接星点。",
                    "与执行器供电并联，靠近负载。","断电放电，核对容量、耐压和电解极性。不能代替独立限流电源。")
        self.module("isolate","信号串阻","1 kΩ 舵机信号串联保护","两端无极性。",
                    "限制异常信号电流，不能隔离电源。",f"检查 {b.volts} 信号兼容性，避免未供电时驱动。")
        self.part("act","位置舵机",f"FS90 类 5 V 兼容 {b.volts} 脉冲，非连续旋转",1,12,32,note="同规格估算。转角不固定，先卸杆核对行程、峰值电流与实测脉宽。")
        self.part("stop","断电开关及支路保护","直流 5 V 2 A 以上，带端子和合适熔断保护",1,4,12)
        self.part("cap","储能电容","470 µF 10 V 有极性，接在负载端子",1,.3,2)
        self.part("isolate","舵机信号串联电阻","1 kΩ 1% 1/8W 轴向 5.08 mm",1,.05,.25)
        pwm_label="TIM2_CH1" if b.legacy else b.pwm
        self.port(f"H{c}",f"A{c}","PWM","host:"+b.pwm,f"{pwm_label} 的 {b.volts} 逻辑信号，先接示波器看脉冲。")
        self.mounted("isolate","RS1","1k",f"C{c}",f"C{c+2}","PWM",key,"信号串接 1 kΩ，不能用于电源回路。")
        self.port(f"J{c+2}",f"E{c+2}",key,key+":SIG","执行器信号，先断动力，核对实物引脚。")
        self.link("GND",key+":GND","aux:GND","负载回流直接回到电源星点，不走面包板或逻辑板。","板外")
        self.link("EXT5","aux:5V","stop:IN","先断开开关，外接 5 V 限流正极至支路保护和断电开关。","板外")
        self.link("ACT5","stop:OUT",key+":V+","开关负载端至执行器正极。绝不从主控或探针取电。","板外")
        self.link("GND","cap:负极","aux:GND","负极至执行器地线端子，与星点相连。","板外")
        self.link("ACT5","cap:正极","stop:OUT","靠近负载端子并联电解正极，断电验极性。","板外")
        self.position+=3

    def display(self):
        b=self.target
        shifted=b.rail=="5V"
        url="https://www.adafruit.com/product/326" if shifted else DISPLAY
        tip=("必须带稳压、自动复位和 I²C 双向电平转换。核实上拉与地址跳线，改为 0x3C。普通 3.3 V 屏不可直连。" if shifted
             else "使用确认含上拉到 3.3 V 的模块。先核对线序和实际地址。")
        self.module("display","OLED","SSD1306 I²C 显示模块",f"{b.rail}、GND、{b.scl} SCL、{b.sda} SDA。7 位地址 0x3C。",
                    "显示四行程序状态，最多每行 16 个英文字符。",tip,url)
        if shifted:
            self.part("display","OLED 显示模块",b.oled,1,48,190,note=tip,url=url)
        else:
            self.part("display","OLED 显示模块","0.96 英寸 SSD1306 128×64 四线 I²C 3.3 V 0x3C 板载上拉",1,8,19)
        for net,end in (("GND","GND"),(b.rail,"VIN" if shifted else "VCC"),("SCL","SCL"),("SDA","SDA")):
            self.position+=1
            c=self.position
            if net in self.bus:self.bus[net].add(c)
            else:
                pin=b.scl if net=="SCL" else b.sda
                self.port(f"H{c}",f"A{c}",net,"host:"+pin,"I²C 开漏输出，上拉仅接 3.3 V。" if not shifted else tip)
            self.port(f"J{c}",f"E{c}",net,"display:"+end,"查丝印接 "+end+"，核对板载上拉及模块电压。")

    def potentiometer(self,pot):
        c=self.position+1
        pin=pot["pin"]
        volts=self.target.volts
        self.module("POT",pot["label"],"B10K 线性电位器",
                    f"CCW 至 GND，CW 至主控 {volts}，滑臂 W 经过 1 kΩ 至 {pin}。",
                    f"顺时针增大，io_adc() 每拍读取 0–{self.target.adc_max}。",
                    "只用同一主控供电。先用欧姆表辨认两端与滑臂，禁止外加电压。")
        self.module("APROTECT","RA1","1 kΩ 串联电阻","无极性，5.08 mm 跨距。",
                    "在滑臂与采样端之间串联限流。","不能用于电平转换或过压保护。")
        self.part("knob",pot["label"],"B10K 线性 10 kΩ 三端旋钮含绝缘帽与引线",1,2,8,
                  note="核对阻值、方向与线性标记，确认两定端间约 10 kΩ。")
        self.part("sense_series","采样串联电阻","1 kΩ 1% 1/8W 轴向 5.08 mm",1,.05,.25)
        self.port(f"H{c}",f"A{c}","AIN","host:"+pin,"模拟输入，来自滑臂的分压。")
        self.mounted("APROTECT","RA1","1k",f"C{c}",f"C{c+2}","AIN","WIPER","模拟输入串联 1 kΩ。")
        for i,net,end,tip in ((1,"GND","CCW","逆时针端至逻辑地。"),(2,"WIPER","W","滑臂至串联电阻。"),
                              (3,self.rail,"CW",f"顺时针端只接主控 {volts}。")):
            self.port(f"J{c+i}",f"E{c+i}",net,"POT:"+end,tip)
            if net in self.bus:self.bus[net].add(c+i)
        self.position+=4

    def bridge(self,cell):
        self.module("HX711","HX711","24 位差分采集板","PB10 读 DOUT，PB11 驱动 PD_SCK。电源与逻辑均为 3.3 V。",
                    "A 通道，128 倍增益，RATE 接地，10 次/秒。","限单电源、四脚数字端、明确支持 3.3 V 的成品板。核对 E 端激励与输出电平。",HX711)
        self.module("CELL",cell["label"],cell["spec"],"全桥 E+、E− 激励，S+、S− 差分信号。",
                    "将物理量变化转为差分电压，送入 HX711 的 A 通道。","按厂家引线表核对四线，禁止凭颜色接线。先检查量程、安装、绝缘及激励。")
        self.module("CLKPD","时钟下拉","10 kΩ 复位下拉","PD_SCK 与 GND 之间。","复位期间让时钟保持低电平。","断电检查阻值和焊点。")
        self.part("adc","HX711 采集板","单电源 3.3 V 逻辑兼容 RATE=0 四脚数字端 A 通道",1,4,16,
                  note="核对附带电路、激励电压与传感器兼容性，不能将 5 V 数据直连 MCU。",url=HX711)
        self.part("cell",cell["label"],cell["spec"],1,*cell["price"],note="四线全桥，核对允许激励、灵敏度、安装方式和机械行程。")
        self.part("pd","时钟下拉电阻","10 kΩ 1% 1/8W 轴向 5.08 mm",1,.05,.25)
        for net,end,pin in (("GND","GND",""),("3V3","VCC",""),("DOUT","DOUT","PB10"),("PD_SCK","PD_SCK","PB11")):
            self.position+=1
            c=self.position
            if pin:self.port(f"H{c}",f"A{c}",net,"host:"+pin,"上拉输入，数据就绪为低。" if pin=="PB10" else "时钟推挽输出，空闲低。")
            else:self.bus[net].add(c)
            self.port(f"J{c}",f"E{c}",net,"HX711:"+end,"核对单电源模块丝印，逻辑只用 3.3 V。")
        self.position+=2
        self.bus["GND"].add(c+2)
        self.mounted("CLKPD","RPD1","10k",f"C{c}",f"C{c+2}","PD_SCK","GND","10 kΩ 下拉，断电确认电阻两端。")
        for net,left,right in (("EXCP","E+","E+"),("EXCN","E-","E-"),("SIGP","A+","S+"),("SIGN","A-","S-")):
            self.link(net,"HX711:"+left,"CELL:"+right,"独立短线，按原厂定义核对极性。桥端不可与数字电源或地擅自并接。","板外")

    def finish_buses(self):
        for net,columns in self.bus.items():
            seq=sorted(columns)
            for i,(a,b) in enumerate(zip(seq,seq[1:])):
                row="BD"[i%2]
                self.link(net,f"@{row}{a}",f"@{row}{b}","同一电源网络的相邻支路，断电验通断。","跨列","bb","跳线")
        for net,points in self.groups.items():
            cols={}
            for x,y in points:cols.setdefault(x,[]).append(y)
            xs=sorted(cols)
            if len(xs)>1:
                if net not in self.bus:raise ValueError("未安排跨列连接 "+net)
                trunk=2 if net==self.rail else 26
                self.board["tracks"].append([net,[xs[0],trunk],[xs[-1],trunk]])
                for ys in cols.values():ys.append(trunk)
            for x,ys in cols.items():
                if min(ys)<max(ys):self.board["tracks"].append([net,[x,min(ys)],[x,max(ys)]])
        if self.position>63:raise ValueError("面包板列数超限。")
        self.board["size"]=[round(10+(self.position-1)*2.54,2),30]
        self.assembly["cols"]=63 if self.position>30 else 30
        # Dense labels go in the assembly drawing. Keep only unique landmarks on copper layout.
        self.board["silk"]=[mark for mark in self.board["silk"] if mark[0].startswith(("R","D"))]
        self.board["silk"]+=[["G",3,4],["+",6,4]]


def io_checks(d):
    lo,hi=(4.75,5.25) if profile(d).rail=="5V" else (3.14,3.46)
    rows=[dict(name="逻辑供电",unit="V",low=lo,high=hi)]
    if not profile(d).legacy:
        rows.extend([dict(name="板型和固件版本与本次交付核对一致",unit="通过填1",low=1,high=1),
                     dict(name="已备份原程序并由外部工具写入和校验",unit="通过填1",low=1,high=1),
                     dict(name="断电重启和真实输入输出已复核",unit="通过填1",low=1,high=1)])
    if external(d):rows.append(dict(name="独立负载端电压",unit="V",low=4.8,high=5.2))
    for p in d["inputs"]:
        rows.append(dict(name=f"{p['id']} 单独触发与释放极性正确",unit="通过填1",low=1,high=1))
    if d["servo"]:
        rows.extend([dict(name="位置脉冲重复周期",unit="ms",low=19,high=21),
                     dict(name="卸载标定及断电保护有效",unit="通过填1",low=1,high=1)])
    if d.get("pot"):
        rows.extend([dict(name="旋钮逆时针端 W 对地电压 / 主控逻辑电压",unit="%",low=0,high=5),
                     dict(name="顺时针转动单调上升，末端 W 对地电压 / 主控逻辑电压",unit="%",low=95,high=100)])
    if d.get("hx711"):
        rows.extend([dict(name="桥路激励及数字电平符合所选规格",unit="通过填1",low=1,high=1),
                     dict(name="空载、已知标准量、失联与复测",unit="通过填1",low=1,high=1)])
    if d["oled"]:rows.append(dict(name="显示内容与故障恢复",unit="通过填1",low=1,high=1))
    for p in d["leds"]:rows.append(dict(name=p["id"]+" 亮灭与指令一致",unit="通过填1",low=1,high=1))
    rows.append(dict(name="逐项实测正常异常及复位场景",unit="通过填1",low=1,high=1))
    return rows


def instructions(c):
    d=c.spec
    b=c.target
    lines=["# 装配与验收","","## 断电准备","",
        "本图适用于桌面教学和低压实验。仅展示逻辑转接板。两种载板二选一，电源和外部模块按端子逐根接线。",
        f"逻辑端按 {logic_ma(d)} mA 外设预算预留，计算依据为每个开集输入 6 mA、触点 2 mA、LED 3 mA、屏 30 mA。用实物额定值和带载测量复核。若余量不足，停止接入并另行设计供电。",
        "移除电源与模块。先查每个同网通断、相邻网络绝缘、电阻值与方向。SWD 下载不接探针供电输出。VTref 仅用于已确认的参考输入。",
        "面包板使用 A–E 半区。载板从元件面看，焊盘号见 PCB 版清单。所有线缆固定后再移动装置。",
        "","## 通道对照","","|功能|信号|引脚|有效电平|稳定时间|程序掩码|","|---|---|---|---|---|---|"]
    if not b.legacy:
        lines[4]=f"{b.name} · {b.chip} · {b.volts} · {b.tool}。"+lines[4]
        if b.rail=="5V":
            lines[5]=lines[5].replace("触点 2 mA、LED 3 mA、屏 30 mA","触点 3 mA、LED 4 mA、屏 40 mA")
        lines[6]="移除电源与模块。逐一检查同网通断、相邻绝缘、电阻和方向。"+b.boot
    for row in d["inputs"]:
        lines.append("|{label}|{id}|{pin}|{active}|{ms} ms|IN_{id}|".format(**row))
    for light in d["leds"]:
        tone=" · "+LAMP_COLORS[light["color"]][0] if "color" in light else ""
        lines.append(("|{label}"+tone+"|{id}|{pin}|高|—|LED_{id}|").format(**light))
    if d.get("pot"):
        lines[5]+=" 旋钮另预留 1 mA。"
        lines.append(f"|{d['pot']['label']}|POT 滑臂经 RA1|{b.knob}|0–{b.adc_max} 码|10 ms|io_adc()|")
    if d.get("hx711"):
        lines[5]+=" 其中为 HX711 与全桥合计预留 20 mA，选型时按实际桥阻、激励和模块额定值复核。"
        lines.append("|HX711 全桥|DOUT / PD_SCK|PB10 / PB11|低就绪|10 SPS|io_fresh / io_adc|")
    if d.get("raw_inputs"):
        lines.append("|原始输入|同拍快照|与上述输入共用|按激活置位|滤波前|io_raw()|")
    if d["oled"]:lines.append(f"|SSD1306|SCL / SDA|{b.scl} / {b.sda}|开漏|—|0x3C|")
    if d["servo"]:lines.append(f"|位置舵机|PWM|{b.pwm}|脉冲|20 ms 周期|servo_us|")
    lines+=["","## 分步通电","","1. 只给主控与低压逻辑供电，先测 3V3、输入静态和动作电压。没有为任何输入提供 5 V 转换。不要将输出接在另一个输出上。",
        "2. 接入一条输入再测一条，确认滤波后的有效方向、串扰和断线行为。常开和开集引线的断开可能与正常释放无区别，不能用作人身安全联锁。",
        "3. 先用示波器、逻辑分析仪或指示灯核对输出，再接实际负载。先核验固件与接线版本一致。"]
    if not b.legacy:
        lines[-3]=f"1. 只给主控 USB 供电，先测 {b.rail_pin} 和输入两态。所有输入必须兼容 {b.volts}。不得将输出接到另一输出。"
        if b.rail=="3V3":lines[-3]+=" 禁止向 GPIO 施加 5 V。"
        if d["oled"]:lines[-3]+=" 显示端仅用 "+b.oled+"。"
    if external(d):lines.append(f"4. 外部 5 V 正极与主控电源始终分离。按 {aux_ma(d)} mA 预留，实际校核所有峰值并给各分支限流。回流直达星点，逻辑地只接一次。")
    if d["servo"]:lines.append(f"5. 固定底座，去除连杆与负载，断开驱动，量 {b.pwm} 上的 1–2 ms 指令。信号保持低电平或断开时给舵机供电，再校准脉宽、运动方向与限位。禁止长时间顶住机械止挡。异常、过热或复位先断动力。0 µs 只表示停止发送，不能证明机构停止或保持。")
    if d.get("pot"):
        lines+=["","## 旋钮与模拟采样","",
                f"断电辨认 B10K 的两个固定端和滑臂。逆时针到底与 W 近似导通的一端为 CCW，接逻辑地 GND。"
                f"CW 接主控 {b.rail_pin}，W 经 RA1（1 kΩ）至 {b.knob}。只用主控逻辑供电，不接外部信号。",
                "先断开采样脚，测 W 对地电压与逻辑电压的比值。顺时针缓慢旋转应从约 0% 升至约 100%。断电后接回。"
                "复测端点、中点、噪声和触发阈值。回放注入的是理想 ADC 原码，未验证实际精度、参考电压、采样时序或断线检测。"]
    if d.get("hx711"):
        lines+=["","## 全桥采集","","仅用单电源 3.3 V 兼容板。断电核对 RATE=0、四线定义和安装方向。激励 E+/E− 由模块提供，信号 S+/S− 接 A+/A−。量激励、静态共模和满量程差分输入，核对实际 AVDD 对应的输入范围。不得凭线色猜测。",
                "检查空载原码、极性和已知标准量，用多个独立参考点复核误差与重复性。原码零不等于物理零。验证冷启动、短时丢样和恢复，区分失联与传感器开路，后者可能返回貌似正常的数值。仿真不证明校准或精度。",
                "示波器检查时钟空闲低，读取一帧 25 脉冲，高电平 0.2–50 µs，低电平至少 0.2 µs。中途暂停调试可能令芯片掉电复位。参见 [AVIA HX711 数据手册]("+HX711+")。"]
        scale=d["hx711"].get("scale")
        if scale:
            lines+=["","### 量程预检","",
                    f"按激励电压等于 AVDD、正向接线、A 通道增益 128 估算，标称 {scale['capacity']} {scale['unit']}、{scale['mv_v']} mV/V。"
                    f"参考量 {scale['reference']} {scale['unit']} 的跨度约 {bridge_counts(scale)} 码，设计窗口 {scale['min']}–{scale['max']} 码。",
                    "估算式为 2²⁴ × 128 × 灵敏度(mV/V) ÷ 1000 × 参考量 ÷ 量程。测量 E+/E− 与 AVDD 比值，检查偏置、方向、共模、电源和余量。此处未实测，不能以理论值代替空载及标准量校准。"]
    lines+=["","## 验证边界","","10 ms 为逻辑步长。计时以 8 MHz HSI 为前提。回放检查指令、滤波和软件输出，机械运动、走时精度、电气裕量和可靠性必须另测。冷启动、断线、故障复位和异常时序均需复验。",
            "SWD 心跳状态低 8 位是应用状态，第 8 位为上一次显示传输应答。low 低 16 位是有效输入，高 16 位是数值。high 低 16 位是位置脉宽，高 16 位是 LED 掩码。","","## 模块核对",""]
    if not b.legacy:
        lines[-5]="10 ms 为逻辑步长。"+b.boundary+" 冷启动、上电瞬态、断线、走时精度和真实输出均需另测。"
        lines[-4]="编译后生成 build/"+b.deliverable+"。当前仅生成文件，不自动写入设备。核实板卡与原程序备份后才可下载。"+(b.boot if b.backend=="pio" else "")
    for key,m in c.modules.items():
        lines.append(f"- **{key} · {m['label']}**　{m['pins']} {m['role']} {m['check']}"+(f" [参考]({m['url']})" if m['url'] else ""))
    return "\n".join(lines)+"\n"


def validate_choice(folder,c):
    from .selection import verify_needs
    chosen=read_json(folder/"decision.json",{}).get("chosen",{})
    if "needs" in chosen:verify_needs(c.target,c.spec,chosen["needs"])


def projected(c):
    from .io_firmware import header, driver
    def dump(val):return json.dumps(val,ensure_ascii=False,indent=2)+"\n"
    return {"io.json":dump(c.spec),"assembly.json":dump(c.assembly),"board.json":dump(c.board),
            "prices.json":dump(c.prices),"bom.csv":"\ufeff"+c.csv(),"装配与验收.md":instructions(c),
            "firmware/io.h":header(c.spec),
            "firmware/main.c":driver(c.spec,(BASE/"firmware"/"io_driver.c").read_text(encoding="utf8"))}


def ownership(folder,c):
    existing=read_json(folder/"inventory.json",{})
    kit=str(read_json(folder/"decision.json",{}).get("brief",{}).get("equipment",""))
    patterns={"host":"(?:STM32)?F103C(?:8|B)","link":"ST[ -]?LINK","display":"SSD1306","key":"常开按键|常开按钮"}
    if not c.target.legacy:
        patterns["host"]={"uno":r"UNO\s*R3","mega":r"MEGA\s*2560","pico":r"(?<![A-Za-z])Pico(?!\s*[2W])","c3":r"ESP32[- ]?C3[- ]?DevKitM[- ]?1"}[c.target.key]
        if c.rail=="5V":patterns.pop("display")
    if c.spec.get("pot"):
        patterns["knob"]=r"(?i)B\s*10\s*K(?![a-z0-9])|10\s*kΩ?\s*线性电位器"
    result=existing.copy()
    # Only credit one explicitly mentioned item. Never assume enough spares.
    for row in c.prices:
        pat=patterns.get(row["code"])
        if pat and row["qty"]==1 and re.search(pat,kit,re.I) and not re.search("没有|未有|缺少|无|待购|不含|不确定",kit):
            result.setdefault(ident(row),True)
    return result


def estimate(folder,c,owned):
    from .assembly import Budget
    b=Budget(folder);b.prices=c.prices;b.owned=owned
    totals="；".join(f"{name} 全套{cost(b.total(v,False))}、补购{cost(b.total(v))}" for v,name in TYPES.items())
    warning=b.risk()
    return totals+("。"+warning if warning else "")


def _guard(folder):
    p=Path(folder).absolute()
    if (p.resolve()!=p or (p/"firmware").resolve()!=p/"firmware" or
            read_json(p/"project.json",{}).get("kind")!="generic" or (p/"circuit.json").exists()):
        raise ValueError("仅支持独立的开放式主控工程。请在方案中选择受支持的板卡。")
    project_board(p)
    return p


def confirm_io(folder,*,complete=True):
    folder=_guard(folder)
    c=Backplane(read_json(folder/"io.json"))
    validate_choice(folder,c)
    for name,value in projected(c).items():
        f=folder/name
        if f.resolve()!=f or not f.is_file() or f.read_text(encoding="utf8").lstrip("\ufeff")!=value.lstrip("\ufeff"):
            raise ValueError(f"{name} 与 I/O 定义不一致。请先备份自改内容，按 io.json 重新执行 io_plan 后复核。")
    if complete:
        for k in ("firmware/logic.c","scenarios.json"):
            if not (folder/k).is_file():raise ValueError("请先实现 "+k+"，再运行完整验证。")
    return c


def apply(folder,spec,*,dry=False):
    folder=_guard(folder)
    c=Backplane(bind(spec,project_board(folder)))
    validate_choice(folder,c)
    m=Model(folder,c.assembly,c.board)
    owned=ownership(folder,c)
    info=f"{len(m.active('bb'))} 步面包板、{len(m.active('pcb'))} 步 PCB。"+estimate(folder,c,owned)
    info+=f"。本次按器材描述和库存估算复用，详见 wiring 的 owned。只有兼容时才可扣减。估价待核对，逻辑附加预留 {logic_ma(c.spec)} mA、外部 5V 预留 {aux_ma(c.spec)} mA。"
    if dry:return info
    data=projected(c)
    if not (folder/"io.json").exists():
        for name in FIXED:
            target=folder/name
            if not target.exists():continue
            if name=="firmware/main.c" and target.read_text(encoding="utf-8-sig")==(
                    BASE/"firmware/default.c").read_text(encoding="utf-8-sig"):continue
            raise ValueError("保护已有自定义文件 "+name+"，请创建独立的开放式工程再规划。")
    if owned and owned!=read_json(folder/"inventory.json",{}):
        data["inventory.json"]=json.dumps(owned,ensure_ascii=False,indent=2)
    dest=folder/"revisions"/(stamp()+"-io")
    if dest.resolve()!=dest:raise ValueError("不能通过链接备份。")
    replaced=[]
    with tempfile.TemporaryDirectory(dir=folder) as td:
        stage=Path(td)
        for name,value in data.items():
            if (folder/name).resolve()!=folder/name:raise ValueError("不能写入链接文件。")
            f=stage/name
            f.parent.mkdir(exist_ok=True)
            f.write_text(value,encoding="utf8",newline="\n")
        Model(stage)
        try:
            for name in data:
                target=folder/name
                if target.is_file() and target.read_bytes()==(stage/name).read_bytes():continue
                target.parent.mkdir(exist_ok=True)
                if target.exists():
                    saved=dest/name
                    saved.parent.mkdir(parents=True,exist_ok=True)
                    saved.write_bytes(target.read_bytes())
                replace_file(stage/name,target)
                replaced.append(name)
            confirm_io(folder,complete=False)
        except Exception:
            for name in reversed(replaced):
                if (dest/name).is_file():replace_file(dest/name,folder/name)
                else:(folder/name).unlink(missing_ok=True)
            raise
    return info+" 已写入工程。请 read firmware/io.h 后实现 firmware/logic.c 与 scenarios.json，再 verify。"
