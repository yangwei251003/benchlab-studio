"""Real linked ADC logic. BENCHLAB_TEST_TARGETS opt-in, like test_board_cpu."""
import os

import pytest

from lab import blackbox, challenge, evidence
from lab.io_plan import apply
from lab.io_trial import run_trial
from lab.pipeline import materialise,run_pipeline
from lab.targets import BOARDS
from lab.workspace import read_json,save_json

requested=os.getenv("BENCHLAB_TEST_TARGETS","")
selection=[b for b in BOARDS.values() if b.knob and (requested=="all" or b.key in requested.split(","))]


@pytest.mark.parametrize("board",selection,ids=lambda b:getattr(b,"key",""))
@pytest.mark.parametrize("digital",[False,True])
def test_compiled_adc_boundary(board,digital,tmp_path):
    p=materialise(dict(title="旋钮原码",goal="独立读回",equipment="B10K"),
                  dict(name=board.name,target=board.key),tmp_path/"仪器")
    apply(p,dict(raw_inputs=digital,inputs=[dict(id="K",label="触点",kind="button",ms=10)] if digital else [],
                 pot=dict(label="调节"),leds=[dict(id="L",label="高位")],oled=digital))
    (p/"firmware/logic.c").write_text('''#include "io.h"
void control(uint32_t now, uint32_t in, Output *out) {
    (void)now;
    out->value=io_adc();
    out->leds=(out->value > IO_ADC_MAX/2u) ? LED_L : 0;
    out->state=(uint8_t)in;
#if IO_HAS_OLED
    io_num(out, 0, 0, out->value);
#endif
}
''',encoding="ascii")
    maximum=board.adc_max
    def check(v,press=False):
        state=int(press and digital)
        want=dict(value=v,leds="L" if v>maximum//2 else "",state=state)
        if digital:want.update(text=str(v))
        return [800,"K" if state else "",{"always":want},v]
    save_json(p/"scenarios.json",[
        dict(name="端点",steps=[check(0),check(maximum,True)]),
        dict(name="中线",steps=[check(maximum//2),check(maximum//2+1,True)])])
    outcome=run_pipeline(p)
    assert outcome["status"]=="verified" and evidence.check(p)[0],outcome
    sim=read_json(p/"build/simulation.json")
    assert sim["runs"][0]["samples"]==[[i*10,0 if i<80 else maximum] for i in range(160)]
    assert challenge.run(p)["status"]=="pass"
    result=run_trial(p,[[10,"",i] for i in range(256)])
    assert [f[4] for f in result["frames"]]==list(range(256))
    extra=blackbox.evaluate(p,{"qa":[dict(name="反例",steps=[[10,"",dict(value=0),maximum]])]})
    assert not extra["ok"] and extra["failures"][0]["detail"]
