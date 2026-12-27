"""Cross-board regressions for user-facing material, transient schedules and review."""
import pytest

from lab.acceptance import scope_of
from lab.assembly import Budget, ident
from lab.blackbox import pack
from lab.io_fixture import times, disconnections
from lab.io_plan import Backplane, estimate
from lab.io_trial import case_for
from lab.team_contract import docs_of
from lab.workspace import save_json


def bp():
    return Backplane(dict(target="mega",pot={"label":"调节"},inputs=[],leds=[{"id":"L","label":"指示"}],oled=True))


def test_budget_risk_tracks_live_and_quoted_amounts(tmp_path):
    c=bp()
    save_json(tmp_path/"prices.json",c.prices)
    b=Budget(tmp_path)
    assert b.risk()==""
    def cap(v):save_json(tmp_path/"decision.json",dict(brief=dict(budget=v)))
    cap("不限")
    assert not b.risk()
    cap(0)
    assert all(x in b.risk() for x in ["预算 ¥0","最低也超","面包板","PCB"])
    lo,hi=b.total("bb")
    cap(lo)
    assert "高估价超" in b.risk("bb") and "最低也超" not in b.risk("bb")
    assert b.risk() in estimate(tmp_path,c,{})
    cap(hi)
    assert not b.risk("bb")
    cap("0 元")
    for r in b.prices:b.mark(r,True)
    assert not b.risk()
    r=next(x for x in b.prices if x["scope"]=="pcb")
    b.mark(r,False)
    b.quote(r,11.58)
    assert "PCB" in b.risk() and not b.risk("bb") and "11.58" in b.risk()
    assert b.overrides[ident(r)]==11.58
    b.quote(r,0)
    assert not b.risk()


def test_preserve_timed_outages_and_clocks():
    spec=bp().spec
    rows=[[200,"",780],[100,"",0]]
    events={"outages":[[50,110],[200,300]],"skips":[[10,60],[90,4294967200]]}
    c=case_for(spec,rows,False,events)
    assert not c["offline"] and c["outages"]==events["outages"]
    assert sum(disconnections(c,30))==16
    assert times(c,30)[1]==70 and times(c,30)[9]==54
    with pytest.raises(ValueError,match="outages"):case_for(spec,rows,True,events)
    with pytest.raises(ValueError,match="outages"):case_for(spec,rows[:1],False,events)
    with pytest.raises(ValueError,match="skips"):case_for(spec,rows,False,dict(skips=[[300,10]]))
    with pytest.raises(ValueError):case_for(spec,rows,False,dict(unknown=1))
    assert len(rows[0])==3


def test_first_complete_draft_then_field_repairs_and_revalidation():
    common="固定底座，逐个操作并在显示稳定后核对状态，观察恢复过程，现场测量后才能确认结果。"*3
    expected={k:common for k in ("setup","operate","limits","checklist")}
    draft={}
    with pytest.raises(ValueError,match="首次"):docs_of(pack({"setup":common}),draft)
    assert not draft
    with pytest.raises(ValueError,match="setup.*limits|limits.*setup"):
        docs_of(pack(dict(expected,setup=common+"接到 GP22",limits=common+"接到 D9")),draft)
    with pytest.raises(ValueError,match="limits.*D9"):
        docs_of(pack(dict(setup=common)),draft)
    with pytest.raises(ValueError):docs_of(pack(dict(wiring=common)),draft)
    assert docs_of(pack(dict(limits=common)),draft)==expected
    with pytest.raises(ValueError,match="首次"):docs_of(pack(dict(limits=common)))


def test_scope_accepts_object_without_breaking_prior_format():
    x=dict(policy="none",reason="无采样器件",criteria={"启动":"指示灯关闭","停机":"输出已关","复位":"清除状态"})
    result=scope_of(pack(x))
    assert dict(result["criteria"])==x["criteria"]
    assert scope_of(pack(result))==result
