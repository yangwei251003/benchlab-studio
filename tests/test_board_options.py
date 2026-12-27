"""Policy, pin allocation, analog input shape and UI-only startup authorization."""
import json

import pytest

from lab import intake, selection
from lab.acceptance import generate
from lab.blackbox import probes
from lab.io_firmware import header
from lab.io_fixture import validate
from lab.io_plan import Backplane, instructions, normalize, ownership, projected
from lab.io_trial import case_for
from lab.team_project import wiring_notes
from lab.targets import BOARDS, board
from lab.workspace import save_json

BRIEF=dict(goal="独立旋钮实验",equipment="B10K 线性电位器",level="进阶",budget="260")


def port(key,n=0):
    return dict(target=key,pot=dict(label="角度"),inputs=[dict(kind="button",id=f"K{i}",label=f"触点{i}") for i in range(n)],
                leds=[dict(id="HIGH",label="上限")],states={"0":"低","1":"高"})


@pytest.mark.parametrize("key,signal,pin,maximum",[
    ("uno","A3",17,1023),("mega","A0",54,1023),("pico","GP27",27,4095)])
def test_analog_interface(key,signal,pin,maximum,tmp_path):
    b=board(key)
    assert b.number(signal)==pin and b.knob==signal and b.adc_max==maximum
    c=Backplane(port(key))
    d=c.spec
    assert normalize(d)==d and not d["inputs"]
    assert "IO_POT "+str(pin) in header(d) and "IO_ADC_MAX "+str(maximum) in header(d)
    assert "io_fresh" not in header(d)
    assert signal in instructions(c)
    assert "POT" in c.modules and "APROTECT" in c.modules
    pins={(r["src"],r["dst"],r["net"]) for r in c.assembly["leads"]}
    assert any("host:"+signal==a and net=="AIN" for a,_,net in pins)
    for terminal,rail in [("CCW","GND"),("W","WIPER"),("CW",b.rail)]:
        assert any("POT:"+terminal in (a,z) and net==rail for a,z,net in pins)
    assert "旋钮方向" in wiring_notes(dict(spec=d,budget="未核"))
    assert not ownership(tmp_path,c)
    save_json(tmp_path/"decision.json",dict(brief=BRIEF))
    assert list(ownership(tmp_path,c).values())==[True]
    assert len(projected(c))>=8
    used=selection.allocation(b,dict(inputs=0,leds=1,pot=True))
    assert used["columns"]==c.position==10
    assert not selection.conflicts(b,dict(inputs=0,pot=True))
    assert selection.conflicts(b,dict(inputs=0))
    assert selection.conflicts(b,dict(pot=True,hx711=True))
    for probe in probes(d):
        assert all(len(step)==4 and 0<=step[3]<=maximum for step in probe["steps"])
    for code in (None,False,-1,maximum+1,"70",3.0):
        with pytest.raises(ValueError):case_for(d,[[100,"",code]],False)
        with pytest.raises(ValueError):validate(d,[dict(name="边界",steps=[[100,"",dict(value=0),code]])],full=False)
    with pytest.raises(ValueError):validate(d,[dict(name="缺采样",steps=[[10,"",dict(value=0)]])],full=False)
    with pytest.raises(ValueError):normalize(dict(port(key),pot={"label":"无效","pin":b.sda}))
    with pytest.raises(ValueError):selection.verify_needs(b,dict(d,pot=None),{"pot":True})
    d0=port(key,1)
    d0["inputs"][0].update(pin=signal)
    with pytest.raises(ValueError):normalize(d0)


@pytest.mark.parametrize("key",list(BOARDS))
def test_pot_limit_model_matches_routing(key):
    b=board(key)
    for n in range(b.maximum+2):
        req=dict(inputs=n,leds=1,pot=True)
        if selection.conflicts(b,req):
            with pytest.raises(ValueError):normalize(port(key,n))
        else:
            c=Backplane(port(key,n))
            assert c.position==selection.allocation(b,req)["columns"]<=63
            assert b.knob not in [x["pin"] for x in c.spec["inputs"]]


@pytest.mark.parametrize("key",["uno","mega","pico"])
def test_analog_acceptance_has_one_sample_impulse(key):
    d=normalize(port(key,1))
    r=dict(source="POT",setup=[],rest=[500,"",20],on=[500,"",99],off=[500,"",20],
           observe=[dict(state=0),dict(state=1)],edge=75,swing=2)
    base,single,change=generate(d,"sample",r)
    assert single["steps"][1]==[10,"",{"always":{"state":0}},99]
    assert [x[3] for x in change["steps"][1:25]]==[77,73]*12
    with pytest.raises(ValueError):generate(d,"sample",dict(r,source="CELL"))
    with pytest.raises(ValueError):generate(d,"sample",dict(r,on=[500,"K0",99]))


def test_auto_requires_complete_fresh_feasible_first_pick(monkeypatch):
    monkeypatch.setattr(intake,"missing_tools",lambda b:[])
    item=dict(name="分压采样",detail="分段指示",level="进阶",target="pico",risk="需实测",
              reason="使用 ADC",estimate="未定",needs=dict(inputs=0,pot=True))
    session=dict(mode="project",brief=BRIEF,choices=intake.interpret([item,dict(item,name="对照",target="uno")],BRIEF))
    assert not intake.auto_reason(session,BRIEF)
    assert intake.auto_reason(session,dict(BRIEF,budget="240"))
    for bad in [dict(mode="quick"),dict(project="003"),dict(choices=[]),dict(brief={}),
                dict(choices=[dict(item,target="study"),item]),dict(choices=[dict(item,needs=dict(inputs=40)),item])]:
        assert intake.auto_reason(dict(session,**bad),BRIEF)
    monkeypatch.setattr(intake,"missing_tools",lambda b:["DUMMY"])
    assert "DUMMY" in intake.auto_reason(session,BRIEF)


def test_offline_knob_and_tool_contract(tmp_path):
    options=intake.local_options(dict(BRIEF,goal="做一个B10K旋钮 ADC 仪表，OLED显示"))
    assert all(o["target"] in ("uno","mega","pico") and o["needs"]["pot"] and not o["needs"]["inputs"] for o in options)
    s=intake.Conversation(tmp_path)
    s.receive("制作旋钮指示器，已有 B10K，预算260元，进阶","project")
    chosen=json.loads(s.tool(dict(action="boards",content='{"pot":true,"inputs":0,"voltage":"3V3"}')))
    assert [row["target"] for row in chosen if not row["conflicts"]]==["pico"]
    with pytest.raises(ValueError):s.tool(dict(action="install",content="uno"))
    assert not list((tmp_path/"projects").iterdir())
