"""Signed bridge measurements are exercised on the actual ARM executable."""
import json

import pytest
from lab.config import available, find_program
from lab.io_fixture import validate, Bridge
from lab.io_plan import apply, normalize, confirm_io
from lab.io_trial import run_trial
from lab.pipeline import materialise, run_pipeline
from lab.evidence import check
from lab.review import export
from lab.exchange import restore
from lab.workspace import read_json


def bridge():
    return dict(inputs=[dict(id="MARK",label="采样标记",kind="button",ms=20)],oled=True,
                leds=[dict(id="FRESH",label="更新")],layout={"width":270,"height":200,"nodes":[["CELL",90,80]]},
                hx711=dict(label="应变桥",spec="四线应变全桥 350 Ω 低压激励",price=[12,28]))


def test_component_consistency_and_ratiometric_scale():
    from lab.io_plan import Backplane,bridge_counts,projected
    d=bridge()
    x=d["hx711"]["scale"]=dict(unit="N",capacity=200,mv_v=2,reference=25,min=400000,max=600000)
    d["leds"]=[dict(id=f"DIO{i}",label=f"光{i}",color=t) for i,t in enumerate(["yellow","green","green","red"])]
    assert bridge_counts(x)==536871
    c=Backplane(d)
    f=projected(c)
    assert c.modules["DIO1"]["title"].startswith("绿色 LED") and "黄色 LED" in f["bom.csv"]
    assert "绿色 LED" in f["bom.csv"] and "红色 LED" in f["bom.csv"]
    assert "IO_REF_NOMINAL 536871" in f["firmware/io.h"] and "536871" in f["装配与验收.md"]
    assert normalize(c.spec)==c.spec
    for overrides in (dict(max=410000),dict(mv_v=5),dict(reference=201),dict(mv_v=0),dict(capacity=False)):
        with pytest.raises(ValueError):bridge_counts(dict(x,**overrides))
    with pytest.raises(ValueError):normalize(dict(d,leds=[dict(d["leds"][0],color="unknown")]))


def vectors():
    return [
        dict(name="差分边界",steps=[
            [400,"",{"always":{"state":0,"value":0,"leds":""}},787],
            [10,"",{"state":1,"value":0,"leds":"FRESH","text":"MIN"},-8388608],
            [90,"MARK",{"state":1,"leds":""},None],
            [10,"MARK",{"state":2,"value":65535,"leds":"FRESH","text":"MAX"},8388607],
            [200,"",{"state":2,"value":65535,"leds":""},None],
            [100,"",{"state":3,"value":65535,"leds":"FRESH"},-1],
            [100,"",{"state":4,"value":0,"leds":"FRESH"},0],
            [100,"",{"state":5,"value":4660,"leds":"FRESH"},4660]]),
        dict(name="双重失联",offline=True,steps=[[1800,"MARK",{"always":{"state":0,"online":False}},None]])]


def test_bridge_rules(tmp_path):
    d=bridge()
    for pin in ("PB10","PB11"):
        d["inputs"][0]["pin"]=pin
        with pytest.raises(ValueError,match="PB10"):normalize(d)
    d=normalize(bridge())
    for v in (True,0.5,-8388609,8388608,"20"):
        data=vectors()
        data[0]["steps"][1][3]=v
        with pytest.raises(ValueError):validate(d,data)
    tests=vectors()
    for step in tests[0]["steps"]:step[3]=None
    with pytest.raises(ValueError,match="原码"):validate(d,tests)
    port=Bridge()
    with pytest.raises(ValueError,match="时钟"):port.frame(40,0,(0,1),0)
    port.pulses=25
    with pytest.raises(ValueError,match="原码"):port.frame(40,-1,(1,1),0)


APP="""#include "io.h"
void control(uint32_t now, uint32_t in, Output *out) {
    (void)now; (void)in;
    static uint8_t count;
    if (io_fresh()) { ++count; out->leds=LED_FRESH; }
    out->state=count;
    out->value=(uint16_t)io_adc();
    io_line(out,0,io_adc()==-8388608 ? "MIN" : io_adc()==8388607 ? "MAX" : "CODE");
}
"""


@pytest.mark.skipif(not (available("unicorn") and find_program("arm-none-eabi-gcc")),reason="ARM")
def test_bridge_replay(tmp_path):
    p=materialise(dict(title="全桥试验",goal="读差分",equipment="F103"),dict(target="f103",name="测量"),tmp_path)
    apply(p,bridge())
    c=confirm_io(p,complete=False)
    assert {"CELL","HX711","CLKPD"}<=c.modules.keys()
    (p/"firmware/logic.c").write_text(APP,encoding="utf8")
    (p/"scenarios.json").write_text(json.dumps(vectors()),encoding="utf8")
    run_pipeline(p)
    assert check(p)[0]
    a,b=read_json(p/"build/simulation.json")["runs"]
    assert a["samples"]==[[400,-8388608],[500,8388607],[800,-1],[900,0],[1000,4660]]
    assert not b["samples"]
    assert run_trial(p,[[940,"",14],[170,"MARK",None]])["samples"][-1]==[900,14]
    from lab.blackbox import evaluate
    metrics=evaluate(p,dict(qa=vectors()))
    assert metrics["ok"] and metrics["repeat"] and len(metrics["groups"]["auto"])==8
    recovery=[c for c in metrics["groups"]["auto"] if c["recoveries"]]
    assert len(recovery)==1 and recovery[0]["nacks"]>0 and recovery[0]["scans"]>=2
    assert metrics["samples"]>=5 and metrics["ticks"]>1200
    bad=vectors()
    bad[0]["steps"][1][2]["state"]=12
    failed=evaluate(p,dict(stress=bad),False)
    assert not failed["ok"] and failed["failures"][0]["detail"][0]["got"]==1
    assert check(p)[0]
    assert "adc_fresh_code" in (p/"build/trace.csv").read_text(encoding="utf-8-sig")
    copy=restore(export(p),tmp_path/"copy")
    assert confirm_io(copy).spec==c.spec
    run_pipeline(copy)
    assert check(copy)[0]
