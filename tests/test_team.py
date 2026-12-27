"""Offline director integration. Deliberately wrong first firmware, real compiler and emulator."""
from __future__ import annotations

from pathlib import Path
import threading
import queue
import zipfile
import pytest

from lab import team_contract as rules
from lab.team_link import Link
from lab.team import Director
from lab.config import available, find_program
from lab.pipeline import materialise
from lab.team_store import Journal, artifact, state_for, exclusive, efficiency, TEAM, sources
from lab.team_project import audit_copy
from lab.evidence import check
from lab.review import export
from lab.workspace import read_json
from lab.blackbox import pack
from tools.crew_stub import BAD, CODE, PLAN, SPEC, Offline, batch


def test_studio_shortcut_tracks_reopened_project_and_running_job(tmp_path):
    from types import SimpleNamespace
    from lab.team_ui import TeamPages
    page=TeamPages()
    earlier=tmp_path/"004"
    latest=tmp_path/"005"
    folders=[latest,earlier]
    page.active=earlier
    page.screen="detail"
    page.team_job=SimpleNamespace(folder=latest,done=threading.Event())
    assert page.team_destination(folders)==latest
    page.team_job.done.set()
    assert page.team_destination(folders)==earlier
    page.team_job=None
    page.screen="team"
    assert page.team_destination(folders)==earlier
    page.screen="conversation"
    page.active=latest
    page.session=SimpleNamespace(data={"project":earlier.name})
    assert page.team_destination(folders)==earlier
    page.session.data["project"]="../004"
    assert page.team_destination(folders)==latest
    assert page.team_destination([]) is None

ARM=pytest.mark.skipif(not (available("unicorn") and find_program("arm-none-eabi-gcc")
                             and find_program("arm-none-eabi-nm")),reason="needs Arm and Unicorn")


def create(home):
    return materialise(dict(title="稳态滤波台",goal="触点滤波验证",equipment="最小系统板"),
                       dict(name="按键反馈",target="f103"),home)


def test_guide_uses_only_design_for_electrical_and_budget():
    from lab.team_project import wiring_notes,guide
    data={k:"固定好底座，观察开关动作，先逐路检查，装载只在现场验收。"*4
          for k in ("setup","operate","checklist","limits")}
    assert rules.docs_of(pack(data))==data
    for line in ["外接稳压到板端", "接 ３．３　Ｖ", "５伏","PB 10", "¥100", "电源接主控", "5V 接 3V3","从USB供电"]:
        with pytest.raises(ValueError,match="接线系统"):
            rules.docs_of(pack({**data,"operate":data["operate"]+line}))
    plan=rules.plan_of(pack(PLAN))
    plan["budget"]="估算 ¥100"
    block=wiring_notes(plan)
    shown=guide(dict(data,wiring=block))
    for term in ("5 V → 主控 USB","3V3 是板端输出","PA1","PB12","1 kΩ","¥100"):
        assert term in shown
    assert "板外负载" not in shown and "HX711" not in shown
    plan["spec"]["servo"]={"id":"AXIS","label":"位置舵机"}
    block=wiring_notes(plan)
    assert "板外负载" in block and "星点" in block and "位置舵机" in block


def test_separation_and_locked_checks():
    p=rules.plan_of(pack(PLAN))
    data=rules.tests_of(pack(batch("stress")),p,"stress")
    for change in [lambda d:d["cases"].pop(), lambda d:d["cases"][0]["steps"][0][2].pop("state"),
                   lambda d:d["cases"][1]["steps"][0].__setitem__(0,10)]:
        altered=batch("stress")
        change(altered)
        with pytest.raises(ValueError):rules.locked(data,altered)
    with pytest.raises(ValueError):rules.code_of(BAD+" void main(){}",p["spec"])
    with pytest.raises(ValueError):rules.verdict('{"approve":{},"repair":{}}',["qa"])
    with pytest.raises(ValueError):rules.decode('{"x":2,"x":3}')
    assert efficiency([dict(kind="turn",ms=10,duration=6),dict(kind="turn",ms=9,duration=3)])==dict(peak=2,busy=6,work=9,overlap=3)


def test_multiplexer_rejects_unknown_sessions():
    class Transport:
        models=["safe"];efforts={};allowed=True
        def __init__(self):self.sent=[];self.i=0
        def _send(self,data):self.sent.append(data)
        def _post(self,method,data):
            self.i+=1
            return self.i
    server=Transport()
    hub=Link(server)
    a,b=hub.channel("a"),hub.channel("b")
    x=a._post("thread/start",{})
    y=b._post("thread/start",{})
    for ident,tid in ((y,"two"),(x,"one")):
        hub._route(dict(id=ident,result=dict(thread={"id":tid})))
    assert a.events.get()["id"]==x
    assert b.events.get()["id"]==y
    for i,tid in enumerate(("two","one","other")):
        hub._route(dict(id=i,method="item/tool/call",params=dict(threadId=tid)))
    assert a.events.get()["id"]==1 and b.events.get()["id"]==0
    assert server.sent[0]["id"]==2 and "error" in server.sent[0]
    assert a.events.empty() and b.events.empty()


def test_incremental_corrections_preserve_inputs_and_checks():
    p=rules.plan_of(pack(dict(PLAN,contract=[f"{i+1}. "+r for i,r in enumerate(PLAN["contract"])])))
    assert p["contract"]==PLAN["contract"]
    before=batch("stress")
    snapshot=pack(before)
    change=[["extend",1,[[180,"",{"leds":""}]]],
            ["expect",1,3,{"state":0}],
            ["variant",1,"慢释放",[[3,[220,"",{"state":0,"leds":""}]]],[3]],
            ["add",dict(name="短触",steps=[[10,"TOUCH",dict(state=0,leds="")]]),[1]]]
    def revise(patch):return rules.tests_of(pack(dict(patch=patch)),p,"stress",before)
    data=revise(change)
    assert pack(before)==snapshot
    assert len(data["cases"])==5
    assert data["cases"][0]["steps"][2]==[180,"",dict(leds="",state=0)]
    assert data["cases"][3]["steps"][2][0]==220
    assert data["cases"][0]["steps"][:2]==before["cases"][0]["steps"]
    for invalid in (["extend",-1,[]],["expect",2,4,{}],["extend",1,[[10,"",{"typo":1}]]],
                    ["delete",1,2],["expect",1,1,{"state":0}],["extend",1,[[10,"TOUCH",{},0]]]):
        with pytest.raises(ValueError):revise([invalid])
    much=[["variant",3,"补充"+str(i),[[2,[21000,"TOUCH",{"always":dict(state=1)}]]],[1,3]] for i in range(9)]
    assert len(revise(much)["cases"])==12
    with pytest.raises(ValueError,match="210 秒"):revise(much+[["extend",1,[[21000,"",{"state":0}]]]])


def test_require_calibration_contract_before_board_release():
    cell=dict(label="全桥",spec="四线应变",price=[10,20])
    d=dict(SPEC,hx711=cell,layout=dict(SPEC["layout"],nodes=SPEC["layout"]["nodes"]+[["CELL",145,90]]))
    with pytest.raises(ValueError,match="参考量"):rules.plan_of(pack(dict(PLAN,spec=d)))
    cell["scale"]=dict(unit="N",capacity=50,mv_v=1,reference=10,min=300000,max=500000)
    p=rules.plan_of(pack(dict(PLAN,spec=d)))
    with pytest.raises(ValueError,match="跨度"):
        rules.code_of(CODE.replace("(void)now;","(void)now; if (io_fresh()) out->value=io_adc();"),p["spec"])


def test_split_maintains_every_frame_and_original_step_ends():
    from copy import deepcopy
    p=rules.plan_of(pack(PLAN))
    data=batch("stress")
    data["cases"][2]["steps"][2][2]={"state":0,"always":{"leds":"LIT"}}
    edits=[["split",3,2,[[150,{}],[50,{"leds":""}]]],
           ["split",3,3,[[20,{}],[60,{"leds":""}]]]]
    after=rules.tests_of(pack(dict(patch=edits)),p,"stress",data)
    a=after["cases"][2]["steps"]
    assert [step[0] for step in a]==[30,150,50,20,60]
    assert a[2][2]["always"]=={"state":1,"leds":""} and a[-1][2]=={"state":0,"always":{"leds":""}}
    for action in (lambda s:s[-2][2]["always"].pop("leds"),lambda s:s[-1][2].pop("state"),
                   lambda s:s[2].__setitem__(1,""),lambda s:s[1].__setitem__(0,170)):
        copy=deepcopy(after)
        action(copy["cases"][2]["steps"])
        with pytest.raises(ValueError):rules.locked(data,copy)
    with pytest.raises(ValueError):rules.revised(data,[["split",3,2,[[150,{}],[40,{}]]]])


def test_journal_lease_and_protection(tmp_path):
    p=create(tmp_path)
    with exclusive(p):
        with pytest.raises(RuntimeError):
            with exclusive(p):pass
    j=Journal(p,"test")
    card=j.stage("qa","qa",{"inputs":2},"提交")
    with pytest.raises(ValueError):artifact(p,card)
    j.approve("qa","有依据的核验")
    assert artifact(p,card)=={"inputs":2}
    j.fence()
    (p/"project.json").write_text("{}",encoding="utf8")
    with pytest.raises(ValueError,match="会话外改动"):j.fence()
    (p/TEAM/"submissions"/card["file"]).write_text("{}",encoding="utf8")
    with pytest.raises(ValueError,match="改变"):artifact(p,card)
    with pytest.raises(ValueError):artifact(p,dict(card,file="../project.json"))


@ARM
def test_repair_real_binary_blind_and_revision(tmp_path):
    p=create(tmp_path)
    link=Offline(broken=True)
    job=Director(p,"local-test",link=link)
    out=job.run()
    assert out["status"]=="completed",job.error
    assert check(p)[0] and all(c["approved"] for c in out["cards"].values())
    assert link.counts["qa"]==link.counts["stress"]==link.counts["docs"]==1 and link.counts["code"]==2
    timeline=[e["kind"] for e in out["events"]]
    released=timeline.index("approve")
    # The independent audit reads the user request before any design exists.
    preliminary=[e for e in out["events"][:released] if e["kind"]=="dispatch"]
    assert [e["to"] for e in preliminary]==["qa"] and not preliminary[0].get("section")
    assert released<timeline.index("dispatch",released)<timeline.index("failure")<timeline.index("return")
    assert out["first"]<out["elapsed"] and out["timing"]["peak"]>=2
    assert artifact(p,out["cards"]["rig"])["ok"] and len(out["changes"])>=2
    assert (p/"firmware/logic.c").read_text(encoding="utf-8-sig")==CODE
    assert state_for(p)["status"]=="completed"
    with zipfile.ZipFile(export(p)) as archive:
        assert not any(TEAM in name or "journal" in name for name in archive.namelist())
    snapshot=sources(p)
    new=audit_copy(p)
    assert new!=p and sources(p)==snapshot and not (new/"build").exists()
    assert read_json(new/"scenarios.json")==read_json(p/"scenarios.json")
    result=Director(new,"local-test",link=Offline()).run()
    assert result["status"]=="completed",result["reason"]
    assert sources(p)==snapshot and check(p)[0]
    assert len(read_json(new/"scenarios.json"))==18
    assert link.counts["scope"]==1 and len(artifact(p,out["cards"]["rig"])["groups"]["guard"])==3


@ARM
def test_no_false_green_then_resume(tmp_path):
    p=create(tmp_path)
    link=Offline(broken=True,refuse=True)
    j=Director(p,"local-test",link=link)
    result=j.run()
    assert result["status"]=="blocked" and "台架失败" in j.error
    assert "final" not in result["cards"] and not check(p)[0]
    # Refusal cannot get a failing artifact approved. A fresh lead only reassigns code.
    second=Offline()
    ok=Director(p,"local-test",resume=True,link=second).run()
    assert ok["status"]=="completed",ok["reason"]
    assert second.counts["qa"]==second.counts["stress"]==0 and second.counts["code"]==1
    assert check(p)[0]


@ARM
def test_slow_editor_does_not_block_bench_or_other_releases(tmp_path):
    from lab.team_store import snapshot_warning
    started=threading.Event()
    class Run(Director):
        def worker(self,k,note):
            if k=="docs":
                if not started.wait(45):raise ValueError("台架被文档阻塞")
            return super().worker(k,note)
        def evaluate(self):
            result=super().evaluate()
            started.set()
            return result
    p=create(tmp_path)
    out=Run(p,"local-test",link=Offline()).run()
    assert out["status"]=="completed",out.get("reason")
    submissions=[e["role"] for e in out["events"] if e["kind"]=="submit"]
    assert submissions.index("rig")<submissions.index("docs")
    assert not snapshot_warning(p,out)
    path=p/"firmware/logic.c"
    path.write_text(path.read_text(encoding="utf8")+"\n",encoding="utf8")
    assert "改动" in snapshot_warning(p,out)
    assert not check(p)[0]


@ARM
def test_worker_escalates_instead_of_abandoning_siblings(tmp_path):
    p=create(tmp_path)
    link=Offline(ask=True)
    out=Director(p,"local-test",link=link).run()
    assert out["status"]=="completed",out["reason"]
    assert link.counts["docs"]==2 and link.counts["coach"]==1 and link.counts["code"]==1
    assert "区分模拟" in [t for k,t in link.prompts if k=="docs"][-1]
    assert len([e for e in out["events"] if e["kind"]=="submit" and e["role"]=="rig"])==1
