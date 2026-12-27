"""Validated, serialisable experiment definitions. No user-supplied Python code."""
from __future__ import annotations

from copy import deepcopy
from .harness import GUIDE as HARNESS_GUIDE, sample as fanout_example, validate_harness
import json
import re

DEVICE = "STM32F103C8/CB"
SUPPORTED_PINS = tuple(f"P{bank}{i}" for bank, pins in (
    ("A", range(9)), ("B", (0, 1, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15))) for i in pins)
SENSORS = {"button": "常开按键", "light": "光敏分压", "pot": "电位器", "none": "仅定时"}
COLORS = {"red": ("红", "#e45051"), "green": ("绿", "#1fbb88"), "amber": ("黄", "#e4a432")}
SCHEMA = """通用电路定义 v1。支持以下四种 JSON，不运行脚本。
RC 低通 {"version":1,"type":"rc","r":10000,"nf":100}。R 单位 Ω，C 单位 nF。
电阻分压 {"version":1,"type":"divider","mv":5000,"top":10000,"bottom":15000,"load":10000}。电源 100–5000 mV，电阻 1 kΩ–1 MΩ，阻值用 Ω。load 填 0 表示未安装负载，禁止短接。
控制器 {"version":1,"type":"controller","device":"STM32F103C8/CB","input":{"kind":"button","pin":"PA0"},"outputs":[{"pin":"PB12","label":"工作指示","color":"red"}],"states":[{"label":"待机","on":[],"when":"pressed","value":30,"goto":1},{"label":"点亮","on":[0],"when":"released","value":30,"goto":0}]}。
同一个输入 kind 为 none（pin 为空字符串）、button（内部上拉，按下低）、pot 或 light（12 位 ADC，越亮越大）。输出 1–5 个，每个为 1kΩ 串低压降 LED，color 只选 red、green、amber。输入输出不能重号，ADC 只选 PA0–PA7，其余支持 PA0–PA8，PB0、PB1、PB5–PB15。状态数组从下标 0 开始，2–16 个，每个状态 on 是点亮的输出下标数组，goto 是触发后的状态下标，循环须覆盖所有状态。when 为 after 延时（value 10–60000 ms）、pressed/released 持续按下/释放（value 10–1000 ms）或 above/below 输入大于等于/小于等于阈值（value 1–4094）。按 10 ms 步长，包含边界测试的完整仿真最多 14000 帧。可改引脚、数量、文字、动作次序和条件。"""+"\n"+HARNESS_GUIDE


def _fields(data, names, place):
    if not isinstance(data, dict) or set(data) != set(names.split()):
        raise ValueError(f"{place} 需要且只允许以下字段：{names}")


def _integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} 须为 {low}–{high} 的整数")


def _label(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w\u4e00-\u9fff][\w \u4e00-\u9fff·-]{0,17}", value):
        raise ValueError("输出和状态名称限 1–18 个汉字、字母、数字、空格、间点与连字符")


def validate(data):
    """Validate every field before it can affect C, diagrams, files or budgets."""
    if not isinstance(data,dict) or data.get("version") != 1 or type(data.get("version")) is not int:
        raise ValueError("需要 version 为 1 的电路定义。")
    if data.get("type")=="harness":return validate_harness(data)
    if data.get("type")=="rc":
        _fields(data,"version type r nf","低通电路")
        _integer(data["r"],100,1000000,"电阻 / Ω")
        _integer(data["nf"],1,10000,"非极性电容 / nF")
        return deepcopy(data)
    if data.get("type")=="divider":
        _fields(data,"version type mv top bottom load","直流分压")
        _integer(data["mv"],100,5000,"输入 / mV")
        for name in ("top","bottom","load"):
            if name=="load" and type(data[name]) is int and not data[name]:continue
            _integer(data[name],1000,1000000,"电阻 / Ω")
        return deepcopy(data)
    _fields(data, "version type device input outputs states", "控制电路")
    if data["type"]!="controller" or data["device"]!=DEVICE:
        raise ValueError("当前自动固件只支持 STM32F103C8/CB。其他平台请使用方案讨论与文档工程。")
    inp = data["input"]
    _fields(inp,"pin kind","输入")
    mode = inp["kind"]
    if not isinstance(mode,str) or mode not in SENSORS:
        raise ValueError("请选择 button、light、pot 或 none 输入")
    allowed = SUPPORTED_PINS[:8] if mode in ("light","pot") else SUPPORTED_PINS
    if (mode=="none" and inp["pin"]!="") or (mode!="none" and inp["pin"] not in allowed):
        raise ValueError("输入脚不适用。ADC 只支持 PA0–PA7，无输入请保留空引脚。")
    used = {inp["pin"]}
    outs, states = data["outputs"],data["states"]
    if not isinstance(outs,list) or not 1<=len(outs)<=5:raise ValueError("需要 1–5 路 LED")
    for i,out in enumerate(outs,1):
        _fields(out,"label pin color",f"输出 {i}")
        if out["pin"] not in SUPPORTED_PINS:raise ValueError(f"不支持的引脚 {out['pin']}。请避开调试、时钟及保留脚。")
        if out["pin"] in used:raise ValueError(f"重复占用 {out['pin']}。请给每个输入和输出分配独立引脚。")
        used.add(out["pin"])
        _label(out["label"])
        if not isinstance(out["color"],str) or out["color"] not in COLORS:raise ValueError("LED 颜色应为 red、green 或 amber")
    if not isinstance(states,list) or not 2<=len(states)<=16:raise ValueError("需要 2–16 个状态")
    choices = {"after"} | ({"pressed","released"} if mode=="button" else
                            {"above","below"} if mode in ("light","pot") else set())
    for i,s in enumerate(states):
        _fields(s,"label on when value goto",f"状态 {i}")
        _label(s["label"])
        if not isinstance(s["when"],str) or s["when"] not in choices:raise ValueError(f"状态 {i} 的触发条件与输入器件不匹配。")
        _integer(s["goto"],0,len(states)-1,"下一状态")
        if not isinstance(s["on"],list):raise ValueError("on 应当是输出编号数组")
        for n in s["on"]:_integer(n,0,len(outs)-1,"LED 下标")
        if len(set(s["on"]))!=len(s["on"]):raise ValueError("on 有重复通道")
        if s["when"] in ("above","below"):_integer(s["value"],1,4094,"ADC 阈值")
        else:
            _integer(s["value"],10,60000 if s["when"]=="after" else 1000,"时间 / ms")
            if s["value"]%10:raise ValueError("时间须为 10 ms 的整数倍")
    frames=1+sum(s["value"]//10 if s["when"]=="after" else
                 4 if s["when"] in ("above","below") else 5+2*(s["value"]//10) for s in states)
    if frames>14000:raise ValueError("包含临界条件的测试周期超过 140 秒，请缩短演示周期。")
    visited=set()
    i=0
    while i not in visited:
        visited.add(i)
        i=states[i]["goto"]
    if len(visited)!=len(states) or i!=0:raise ValueError("存在不可达状态或无法返回初始状态，请核对 goto。")
    if mode!="none" and all(s["when"]=="after" for s in states):
        raise ValueError("器件已选，但状态机没有读取输入。请增加触发条件或切换为 none。")
    if set(range(len(outs)))!={k for s in states for k in s["on"]}:
        raise ValueError("存在从未使用的输出。请修正 on 下标或删掉多余的 LED。")
    return deepcopy(data)


def state_rule(s):
    if s["when"] in ("above","below"):
        return "ADC " + ("≥ " if s["when"]=="above" else "≤ ") + str(s["value"])
    return {"pressed":"按下", "released":"松开", "after":"等待"}[s["when"]] + f" {s['value']} ms"


def make(sensor, outputs, states):
    return validate(dict(version=1,type="controller",device=DEVICE,
        input={"kind":sensor,"pin":"PA0" if sensor!="none" else ""},
        outputs=[dict(pin=f"PB{12+i}",label=o[0],color=o[1]) for i,o in enumerate(outputs)],
        states=[dict(label=s[0],on=s[1],when=s[2],value=s[3],goto=(i+1)%len(states)) for i,s in enumerate(states)]))


def examples():
    signals=[("红灯","red"),("黄灯","amber"),("绿灯","green")]
    return {
        "fanout":fanout_example(),
        "sensorport":fanout_example(False),
        "crossing": make("button",signals,[
            ("等待请求",[2],"pressed",40),("清场",[1],"after",1500),
            ("行人通行",[0],"after",4000),("确认松开",[0],"released",50)]),
        "timed":make("none",signals,[
            ("通行",[2],"after",4500),("减速",[1],"after",1500),("停止",[0],"after",4000)]),
        "night":make("light",[("夜灯","amber")],[
            ("明亮待机",[],"below",1450),("暗处点亮",[0],"above",2350)]),
        "lightmeter":make("light",[("暗区","red"),("亮区","green")],[
            ("亮度充足",[1],"below",1650),("环境偏暗",[0],"above",2400)]),
        "threshold":make("pot",[("低位","green"),("高位","red")],[
            ("正常",[0],"above",2700),("超过阈值",[1],"below",1900)]),
        "delay":make("button",[("工作灯","green")],[
            ("待机",[],"pressed",30),("工作",[0],"after",3000),("等待松手",[],"released",40)]),
        "toggle":make("button",[("状态灯","green")],[
            ("熄灭",[],"pressed",30),("点亮确认",[0],"released",30),("点亮",[0],"pressed",30),("熄灭确认",[],"released",30)]),
        "blink":make("none",[("节拍灯","red")],[("点亮",[0],"after",500),("熄灭",[],"after",500)]),
        "divider":dict(version=1,type="divider",mv=5000,top=10000,bottom=15000,load=0),
        "loaded":dict(version=1,type="divider",mv=5000,top=10000,bottom=15000,load=10000),
        "filter":dict(version=1,type="rc",r=10000,nf=100),
        "lowfilter":dict(version=1,type="rc",r=10000,nf=1000)
    }


def parse(source: str):
    if len(source)>32000:raise ValueError("电路定义过大，请拆分模块")
    def pairs(values):
        d=dict(values)
        if len(d)!=len(values):raise ValueError("电路定义含有重复键")
        return d
    try:
        return validate(json.loads(source,object_pairs_hook=pairs))
    except json.JSONDecodeError as e:
        raise ValueError(f"电路 JSON 第 {e.lineno} 行第 {e.colno} 列有误。{e.msg}") from e
