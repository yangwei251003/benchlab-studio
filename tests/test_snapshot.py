"""Read one physical GPIO snapshot, then compare raw and qualified views independently."""
import json
from pathlib import Path
import pytest

from lab.config import available,find_program,BASE
from lab.io_plan import apply,normalize
from lab.io_firmware import driver,header
from lab.pipeline import materialise,run_pipeline
from lab.io_trial import run_trial
from lab.evidence import check

SPEC=dict(inputs=[dict(id="K",label="手动",kind="button",ms=30),
                  dict(id="PHOTO",label="光电",kind="oc",active="high",pin="PB8",ms=30)],
          leds=[dict(id="RUN",label="使能")])

APP="""#include "io.h"
void control(uint32_t now, uint32_t in, Output *out) {
    (void)now;
    static unsigned up, ready;
    uint32_t raw=io_raw();
    if (!(raw & IN_K)) { if(up<3u) ++up; if (up==3u) ready=1; }
    else up=0;
    out->state=(uint8_t)ready;
    out->value=(uint16_t)raw;
    if(ready && (in & IN_K)) out->leds=LED_RUN;
}
"""


def test_raw_opt_in():
    legacy=normalize(SPEC)
    base=(BASE/"firmware/io_driver.c").read_text(encoding="utf8")
    assert driver(legacy,base)==base and "io_raw" not in header(legacy)
    with pytest.raises(ValueError):normalize(dict(SPEC,raw_inputs=1))
    new=normalize(dict(SPEC,raw_inputs=True))
    assert "io_raw" in header(new)
    assert driver(new,base).count("REG(GPIOA+8)")==base.count("REG(GPIOA+8)")
    with pytest.raises(ValueError):driver(new,"bad source")


@pytest.mark.skipif(not (available("unicorn") and find_program("arm-none-eabi-gcc")),reason="ARM")
@pytest.mark.parametrize("bridge",[False,True])
def test_distinguish_identical_debounced_trajectories(tmp_path,bridge):
    p=materialise(dict(title="采样试验",goal="启动时输入的辨识",equipment="F103"),
                  dict(target="f103",name="采样"),tmp_path)
    hw=dict(SPEC,raw_inputs=True)
    if bridge:hw["hx711"]=dict(label="压力",spec="四线全桥",price=[5,10])
    apply(p,hw)
    def step(dt,active,**expect):
        return [dt,active,expect]+([-193] if bridge else [])
    tests=[
        dict(name="长松开",steps=[step(1000,""),step(30,"K",leds="RUN",value=1,state=1)]),
        dict(name="反复短脉冲",steps=[step(20,"K",value=1),step(20,"",value=0)]*25
               +[step(30,"K",leds="",value=1,state=0)]),
        dict(name="高有效",steps=[step(50,""),step(20,"PHOTO",value=2),step(20,"",value=0)])]
    (p/"firmware/logic.c").write_text(APP,encoding="utf8")
    (p/"scenarios.json").write_text(json.dumps(tests),encoding="utf8")
    run_pipeline(p)
    assert check(p)[0]
    def frames(i):
        return run_trial(p,[row[:2]+row[3:] for row in tests[i]["steps"]])["frames"]
    a,b,c=map(frames,range(3))
    assert [r[2] for r in a]==[r[2] for r in b] and [r[1] for r in a]!=[r[1] for r in b]
    assert a[-1][6]==1 and b[-1][6]==0
    assert all(r[1]==r[4] for r in a+b+c)
