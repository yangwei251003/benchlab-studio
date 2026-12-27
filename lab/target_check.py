"""Build and execute a self-contained diagnostic in a disposable directory."""
from pathlib import Path
import json
import tempfile
import time

from .config import BASE, PYTHON
from .hardware import build, current_build, run
from .io_plan import apply
from .pipeline import materialise
from .target_tools import require
from .workspace import read_json, save_json


def exercise(b, progress=lambda note:None):
    start = time.monotonic()
    require(b)
    with tempfile.TemporaryDirectory(prefix="benchlab-") as temp:
        p=materialise({"title":"工具自检","goal":"周期与输入输出","equipment":"无"},
                      {"name":"诊断","target":b.key}, Path(temp))
        apply(p,dict(inputs=[dict(id="K",label="按键",kind="button",ms=30),
                             dict(id="S",label="传感",kind="oc",ms=10,active="high")],
                     oled=True,servo=dict(id="AX",label="位置"),
                     leds=[dict(id="L",label="工作")],raw_inputs=True))
        (p/"firmware/logic.c").write_text('''#include "io.h"
static uint32_t seq=9;
void control(uint32_t now,uint32_t in,Output *out) {
    out->state=(uint8_t)io_raw();
    out->value=(uint16_t)(++seq+now/130UL);
    out->leds=(in&IN_K) ? LED_L : 0;
    out->servo_us=(in&IN_S) ? 1650 : 0;
    io_line(out,0,io_online() ? "READY" : "WAIT");
    io_num(out,1,0,out->value);
}
''',encoding="ascii")
        save_json(p/"scenarios.json",[
            dict(name="通道与滤波",steps=[[20,"K",dict(state=1,leds="",value=11)],
                [10,"K S",dict(state=3,leds="L",servo=1650)],
                [900,"",dict(state=0,value=109,text="READY",servo=0,leds="")]]),
            dict(name="屏幕无应答",offline=True,steps=[
                [1000,"S",dict(always=dict(online=False,servo=1650,leds=""),text="WAIT")]]),
            dict(name="重新插屏",outages=[[900,1860],[3850,4920]],steps=[
                [900,"",dict(online=True)],[960,"K",dict(online=False,leds="L")],
                [1990,"S",dict(online=True,text="READY",servo=1650)],
                [1070,"",dict(online=False)],[1900,"",dict(online=True,text="READY")]])])
        progress("正在调用 "+b.tool+"，构建临时固件…")
        message=build(p)
        progress("正在核对最终镜像并执行 "+b.cpu+" 指令…")
        r=json.loads(run([PYTHON,"-X","utf8","-m","lab.io_fixture",p],BASE,timeout=90,stdout_only=True))
        info=read_json(p/"build/result.json")
        if r["sha256"]!=info["sha256"] or not current_build(p) or r["target"]!=b.key:
            raise ValueError("自检固件不匹配，请核对工具链。")
        return dict(target=b.key,board=b.name,tool=b.tool,ready=True,physical=False,build=message,
                    ticks=r["ticks"],checks=r["checks"],sha256=r["sha256"],seconds=round(time.monotonic()-start,2),
                    boundary=b.boundary)
