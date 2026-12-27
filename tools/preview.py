"""Build an anonymized, self-contained UI example from a disposable engineering fixture."""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import sys
import tempfile

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))

SOURCE="""#include "io.h"
static uint16_t value;
void control(uint32_t now, uint32_t in, Output *out) {
    (void)now;
    if (!(in & IN_HOLD)) value=(uint16_t)io_adc();
    out->value=value;
    out->state=(in & IN_HOLD) ? 1u : 0u;
    out->leds=out->state ? LED_PAUSE : LED_LIVE;
    out->servo_us=(uint16_t)(1000UL+1000UL*value/IO_ADC_MAX);
    io_line(out,0,out->state ? "HOLD" : "LIVE");
    io_line(out,1,"ADC");
    io_num(out,1,5,value);
    io_line(out,2,"PWM");
    io_num(out,2,5,out->servo_us);
}
"""


def preview(home,key,path):
    from lab.evidence import check
    from lab.io_plan import apply
    from lab.io_report import export_report
    from lab.pipeline import materialise,run_pipeline
    from lab.targets import board
    from lab.workspace import save_json
    b=board(key)
    info=dict(title=b.short+" · 旋钮与采样保持",goal="旋钮输入、按键滤波、锁定指令与断屏恢复",equipment="无")
    p=materialise(info,dict(name="采样保持",target=b.key),home)
    apply(p,dict(inputs=[dict(id="HOLD",kind="button",label="按住保留",ms=30)],
                 pot=dict(label="角度旋钮"),leds=[dict(id="LIVE",label="跟随",color="green"),
                 dict(id="PAUSE",label="保持",color="yellow")],servo=dict(id="ARM",label="纸指针"),
                 oled=True,states={"0":"实时跟随","1":"保持指令"}))
    (p/"firmware/logic.c").write_text(SOURCE,encoding="ascii",newline="\n")
    top=b.adc_max
    mid=top//2
    follow=dict(leds="LIVE",state=0,text="LIVE")
    hold=dict(leds="PAUSE",state=1,text="HOLD",value=mid,servo=1499)
    save_json(p/"scenarios.json",[
        dict(name="转动旋钮，按住锁定，再松开",steps=[
            [900,"",dict(follow,value=0,servo=1000),0],
            [380,"",dict(follow,value=top//4),top//4],
            [450,"",dict(follow,value=mid,servo=1499),mid],
            [20,"HOLD",dict(always=follow),mid],
            [840,"HOLD",dict(always=hold),top],
            [800,"HOLD",dict(always=hold),top//4],
            [20,"",dict(always=hold),top//4],
            [660,"",dict(follow,value=top//4),top//4],
            [510,"",dict(follow,value=mid),mid],
            [500,"",dict(follow,value=3*top//4),3*top//4],
            [950,"",dict(follow,value=top,servo=2000),top]]),
        dict(name="接触抖动、断屏与恢复",outages=[[1000,2440]],steps=[
            [980,"",dict(follow,online=True),mid],
            [20,"HOLD",dict(always=follow),mid],
            [800,"",dict(follow,value=top,online=False),top],
            [640,"HOLD",dict(hold,online=False),mid],
            [1050,"",dict(follow,value=0,online=True),0]]),
        dict(name="计时丢拍与 32 位回绕",skips=[[300,4294966800],[700,250]],steps=[
            [300,"",dict(follow,value=mid),mid],[50,"HOLD",hold,mid],
            [1000,"HOLD",dict(always=hold),0],[900,"",dict(follow,servo=2000),top]])])
    r=run_pipeline(p)
    if not check(p)[0]:raise ValueError(r["summary"])
    print(r["summary"])
    print(export_report(p,path))


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination",type=Path,help="new HTML file")
    cli.add_argument("--board",choices=("pico","uno","mega"),default="pico")
    a=cli.parse_args()
    if a.destination.suffix.lower()!=".html" or a.destination.exists():cli.error("Use a new .html file.")
    with tempfile.TemporaryDirectory(prefix="bench-preview-") as home:
        os.environ["BENCHLAB_HOME"]=home
        from PySide6.QtWidgets import QApplication
        app=QApplication(["BenchLab"])
        app.setStyle("Fusion")
        preview(Path(home),a.board,a.destination.resolve())


if __name__=="__main__":main()
