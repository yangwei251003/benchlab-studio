"""Blind controls have to reject both insensitive and over-sensitive code."""
import pytest
from lab.acceptance import generate, release_of, scope_of
from lab.blackbox import pack, evaluate
from lab.io_plan import normalize, apply
from lab.hardware import build
from lab.config import available, find_program
from lab.pipeline import materialise


def sensor():
    return normalize(dict(
        inputs=[dict(id="RESET",label="复位输入",kind="contact",ms=60)],
        leds=[dict(id="TRIP",label="报警灯")],states={"0":"平稳","1":"超过"},
        hx711=dict(label="测力头",spec="四线应变桥",price=[15,30])))


def relation():
    return dict(source="CELL",setup=[],rest=[1000,"",-42000],on=[1200,"",-68000],off=[1200,"",-40000],
                observe=[dict(state=0),dict(state=1)],edge=-55000,swing=700)


def test_relation_checks_and_stimulus_direction():
    d=sensor()
    scope=scope_of(pack(dict(policy="sample",reason="采样信号临界抗扰",
        criteria=[["有效","施加持续压力"],["复位","完全卸下压力"],["抖动","越限抗短触"]])))
    relation0=relation()
    control=dict(note="已核对独立条件及输入极性",probe=relation0)
    _,r=release_of(pack(control),dict(spec=d,scope=scope))
    samples=generate(d,"sample",r)
    assert r==relation0 and len(samples)==3
    assert samples[2]["steps"][1]==[100,"",{"always":{"state":0}},-55700]
    assert samples[2]["steps"][2][3]==-54300 and samples[2]["steps"][-1][2]=={"state":0}
    for override in (dict(observe=[{"state":0},{"state":0}]),dict(on=r["rest"]),dict(swing=0),dict(source="RESET"),
                     dict(setup=[[90,"",0]]),dict(edge=100),dict(setup=[[60000,"",0]])):
        with pytest.raises(ValueError):generate(d,"sample",dict(r,**override))
    c=dict(source="RESET",setup=[],rest=[1000,"",0],on=[1000,"RESET",0],off=None,
           observe=[{"leds":""},{"leds":"TRIP"}])
    series=generate(d,"contact",c)
    assert series[1]["steps"][1]==[50,"RESET",{"always":{"leds":""}},0]
    with pytest.raises(ValueError):generate(d,"contact",dict(c,on=[1000,"RESET",-1]))


@pytest.mark.skipif(not (available("unicorn") and find_program("arm-none-eabi-gcc")),reason="ARM")
def test_three_guards_execute_real_firmware(tmp_path):
    d=sensor()
    suite=dict(guard=generate(d,"sample",relation()))
    p=materialise(dict(title="测力台",goal="滤波对照",equipment="F103"),dict(target="f103",name="力"),tmp_path)
    apply(p,d)
    src="""#include "io.h"
void control(uint32_t now,uint32_t in,Output *out) {
    (void)now; (void)in;
    static unsigned count;
    if(io_fresh()) count=io_adc() < -55000 ? count+1 : 0;
    out->state=(count >= LIMIT);
    out->leds=out->state;
}
"""
    def trial(limit):
        (p/"firmware/logic.c").write_text(src.replace("LIMIT",str(limit)),encoding="utf8")
        build(p)
        return evaluate(p,suite,False)
    immediate=trial(1)
    assert [f["index"] for f in immediate["failures"]]==[2,3]
    assert trial(3)["ok"]
    assert not trial(500)["ok"]
