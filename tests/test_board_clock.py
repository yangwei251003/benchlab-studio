"""Cross-ABI tests for dropped input slots and the independent wraparound clock."""
from copy import deepcopy
import os
import pytest

from lab import challenge,evidence
from lab.io_fixture import times,validate
from lab.io_plan import apply,normalize
from lab.pipeline import materialise,run_pipeline
from lab.targets import BOARDS
from lab.team_contract import locked
from lab.workspace import read_json,save_json


def io(key):
    return normalize(dict(target=key,inputs=[dict(id="K",kind="button",label="触点",ms=30)],
                          leds=[dict(id="L",label="指示")]))


CLOCK=[[10,60],[30,4294967200],[60,20]]
EXPECTED=[0,70,80,4294967290,4,14,44]


@pytest.mark.parametrize("bad",[
    [],1,False,"",None,[[0,10]],[[10,0]],[[10,-1]],[[20,10],[10,10]],[[10,10],[10,10]],
    [[10,False]],[[10,2.5]],[[10,9]],[[11,20]],[[70,10]],[[10,4294967300]],[[10,20,30]]])
def test_jump_rejected(bad):
    with pytest.raises(ValueError):times(dict(skips=bad),7)


def test_step_clock_and_protected_stimuli():
    assert times(dict(skips=CLOCK),7)==EXPECTED
    assert times({},4)==[0,10,20,30]
    case=dict(name="跳变",skips=CLOCK,steps=[[70,"K",dict(value=44)]])
    validate(io("mega"),[case],full=False)
    with pytest.raises(ValueError):validate(io("f103"),[case],full=False)
    old=dict(cases=[case])
    new=deepcopy(old)
    new["cases"][0]["skips"].pop()
    with pytest.raises(ValueError):locked(old,new)


req=os.getenv("BENCHLAB_TEST_TARGETS","")
selected=[b.key for b in BOARDS.values() if not b.legacy and (req=="all" or b.key in req.split(","))]


@pytest.mark.parametrize("key",selected)
def test_delivered_firmware_clock_is_target_abi_argument(tmp_path,key):
    p=materialise(dict(title="漏采样与回绕",goal="时钟变化时不伪造输入",equipment="无"),
                  dict(name="测试",target=key),tmp_path)
    apply(p,io(key))
    (p/"firmware/logic.c").write_text('''#include "io.h"
void control(uint32_t now, uint32_t in, Output *out) {
    static uint32_t previous;
    out->state = (uint8_t)(now - previous > 10UL);
    out->value = (uint16_t)now;
    out->leds = (in & IN_K) ? LED_L : 0;
    previous = now;
}
''',encoding="ascii")
    steps=[[10,"K",dict(state=int(i in (1,3,6)),leds="L" if i>=2 else "",value=t%65536)]
            for i,t in enumerate(EXPECTED)]
    save_json(p/"scenarios.json",[dict(name="时钟突变",skips=CLOCK,steps=steps),
            dict(name="正常复位",steps=[[210,"",dict(state=0,value=200,leds="")]])])
    result=run_pipeline(p)
    assert result["status"]=="verified" and evidence.check(p)[0],result
    r=read_json(p/"build/simulation.json")
    assert r["runs"][0]["clock_ms"]==EXPECTED
    assert "clock_ms" not in r["runs"][1]
    assert "firmware_now_ms" in (p/"build/trace.csv").read_text(encoding="utf-8-sig")
    assert challenge.run(p)["status"]=="pass"
