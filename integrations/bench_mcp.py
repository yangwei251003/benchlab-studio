"""Optional read-only MCP tools. No project data, network, credentials or devices."""
from __future__ import annotations

from pathlib import Path
import sys

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from lab.lesson import solve
from lab.circuit import Circuit
from lab.spec import parse, SCHEMA
from lab.intake import LIBRARY, local_options
from lab.board import layout

app=FastMCP("benchlab",instructions="低压电子实验。只读计算与比较，所有结果都是软件资料。")
safe=ToolAnnotations(readOnlyHint=True,destructiveHint=False,idempotentHint=True,openWorldHint=False)


@app.tool(annotations=safe)
def calculate(question:str)->dict:
    """计算组合逻辑真值表、单颗 LED 限流、分压、直流电阻网络或一阶 RC 低通。物理量须含单位。电阻网络首行写「电阻网络 5 V」，其后每行写「R1 VCC A 1 kΩ」这样的电阻，地为 GND。"""
    answer=solve(question)
    if not answer:raise ValueError("题型不匹配。请核实假设和单位。")
    return {k:v for k,v in answer.data().items() if k not in ("curve","axes")}


@app.tool(annotations=safe)
def catalog()->dict:
    """返回内置方案键、难度和适用范围，以及自定义电路格式。"""
    return {"directions":LIBRARY,"schema":SCHEMA}


@app.tool(annotations=safe)
def compare(goal:str,equipment:str,budget:str,level:str)->list[dict]:
    """比较 2–3 个候选方案，预算填人民币金额或不限，难度选入门、进阶、挑战。没有写入或选择。"""
    brief=dict(goal=goal,equipment=equipment,budget=budget,level=level)
    if any(len(s)>3000 for s in brief.values()):raise ValueError("请缩短输入。")
    return local_options(brief)


@app.tool(annotations=safe)
def boards(needs:dict)->list[dict]:
    """Compare targets without touching projects. inputs/leds/ram integers, servo/oled/pot/hx711/swd booleans,
    voltage '5V' or '3V3', prefer board key, unsupported list. Returns tool names, never paths.
    """
    from lab.selection import compare as compare_boards
    return compare_boards(needs)


@app.tool(annotations=safe)
def inspect_io(definition:str)->dict:
    """预检开放式 I/O JSON。须显式给出 target。返回主控引脚、载板网络和材料，未编译或操作设备。"""
    import json
    from lab.io_plan import Backplane,logic_ma
    if len(definition)>65536:raise ValueError("定义过长。")
    data=json.loads(definition)
    if not isinstance(data,dict) or not data.get("target"):raise ValueError("请先通过 boards 选型并明确 target。")
    c=Backplane(data)
    pads,tracks,nets=layout(c.board)
    d=c.spec
    return dict(target=c.target.key,tool=c.target.tool,logic=c.target.volts,load_ma=logic_ma(d),
                inputs=d["inputs"],leds=d["leds"],servo=d["servo"],
                oled=dict(scl=c.target.scl,sda=c.target.sda) if d["oled"] else None,
                nets=list(nets),pads=len(pads),materials=[{k:r[k] for k in ("item","spec","qty","lo","hi","scope")} for r in c.prices],
                boundary="几何和接口预检，未编译、未仿真、未实物测量。")


@app.tool(annotations=safe)
def inspect_circuit(definition:str)->dict:
    """输入电路定义 JSON 字符串。预检器件、引脚、连通和几何，返回映射、网络及估算用料。"""
    c=Circuit(parse(definition))
    pads,tracks,nets=layout(c.board)
    return dict(kind=c.spec["type"],pin_map=c.pins,nets=list(nets),pads=len(pads),
                materials=[{k:r[k] for k in ("item","spec","qty","lo","hi","scope")} for r in c.prices],
                boundary="几何预检，未编译、未仿真、未实物测量。")


if __name__=="__main__":
    app.run(transport="stdio")
