"""Independent challenges use fresh input and cannot survive newer receipts."""
import pytest
from lab import challenge, pipeline
from lab.evidence import check
from lab.intake import catalogue
from lab.team_replay import EVENT_TITLES, public_events


def test_rc_and_loaded_network():
    assert "27 组" in challenge.tolerances(catalogue("loaded")["spec"])
    assert "45 个" in challenge.tolerances(catalogue("filter")["spec"])
    with pytest.raises(ValueError):challenge.tolerances({"type":"unknown"})


def test_readonly_challenge_staleness(tmp_path,monkeypatch):
    folder=pipeline.materialise(dict(title="分压",goal="负载检查"),catalogue("loaded"),tmp_path)
    with pytest.raises(ValueError):challenge.run(folder)
    pipeline.run_pipeline(folder)
    image=folder/"build/receipt.json"
    original=image.read_bytes()
    a=challenge.run(folder)
    assert a["status"]=="pass" and "27 组" in a["summary"] and challenge.current(folder)==a
    assert check(folder)[0] and image.read_bytes()==original
    def fail(*args,**kwargs):
        raise ValueError("故意中断")
    with monkeypatch.context() as m:
        m.setattr(challenge,"invoke",fail)
        with pytest.raises(ValueError):challenge.run(folder)
        assert challenge.current(folder)["status"]=="failed"
        m.setattr(challenge,"engine",lambda:"changed")
        assert not challenge.current(folder)
    assert check(folder)[0]
    image.write_bytes(original+b"\n")
    assert check(folder)[0] and not challenge.current(folder)
    image.write_bytes(original)
    assert challenge.current(folder)
    (folder/"circuit.json").write_text("{}",encoding="utf8")
    assert not challenge.current(folder)
    with pytest.raises(ValueError):challenge.run(folder)


def test_unknown_clock_and_public_fields():
    item=dict(role="code",phase="working",kind="update",ms=1000)
    full=dict(item,note="secret",threadId="secret",to="secret",section="secret",path="secret")
    items=public_events({"events":[full,dict(item,kind="secret"),dict(item,phase="secret")]})
    assert items==[dict(item,to="",section="")]
    with pytest.raises(ValueError):public_events({"events":[item,dict(item,ms=999)]})
    with pytest.raises(ValueError):public_events({"events":[]})


def test_independent_controller_crosses_thresholds():
    spec={"input":{"kind":"adc"},"states":[{"when":"above","value":2550,"goto":1},
                                              {"when":"below","value":1550,"goto":0}]}
    v=challenge.samples(spec)
    assert v==challenge.samples(spec)
    assert {1549,1550,1551,2549,2550,2551}<={val for step,val in v}
    for (cur,val),(nxt,_) in zip(v,v[1:]):
        assert nxt==(int(val>1550) if cur else int(val>=2550))


def test_studio_forge_events_use_public_labels():
    keys = ("probe", "turn", "catalogued", "pinout", "port_review", "reuse_driver")
    source = [dict(role="code", phase="working", kind=k, ms=i, note="untrusted")
              for i, k in enumerate((*keys, "private-event"))]
    exported = public_events({"events": source})
    assert [row["kind"] for row in exported] == list(keys)
    assert all(EVENT_TITLES[row["kind"]].strip() and "note" not in row for row in exported)
