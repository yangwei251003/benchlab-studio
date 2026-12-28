"""Offline consistency tests. Simulated repository, board and measurements never leave tmp_path."""
from copy import deepcopy
import json
from pathlib import Path
import zipfile

import pytest

from lab import forge_contract as c, forge_checks as checks, forge_store as db, forge_sources
from lab import forge_exchange as handover, forge_firmware as fw, forge_sdk
from lab import forge_wiring as wires
from lab.team_store import Journal
from test_forge_core import APP, DRIVER, PLAN, RAW, BOARDS, FQ, NOTES, SCRIPT


def fixture_report(seed):
    rows=[dict(passed=True,name=f"loop{i}",duration=100,step=5,start=0,checks=21,ticks=20,
               transactions=42,detects_silence=True,error="",files={},trace_sha256=db.digest(bytes([seed,i])))
          for i in range(4)]
    return dict(passed=True,failed=[],sensitive=4,checks=84,scenarios=4,ticks=80,transactions=168,
                errors={},reads={"i2c:0x31":80},writes={"usb":80},cases=rows,
                endpoints={"i2c:0x31":80},calls={"wireBegin":4,"serialBegin":4,"i2c":80,"serialWrite":80})


@pytest.fixture
def signed_fixture(tmp_path,monkeypatch):
    home=tmp_path/"local"
    folder=db.create(home,"private prompt · example only")
    url="https://www.ti.com/product/NEW872"
    def news(url,hosts,**kwargs):
        return url,"text/html",b"<title>Local test</title><p>NEW872 register byte order; artificial example for regression.</p>"
    monkeypatch.setattr(forge_sources,"_download",news)
    doc=db.source_index(home,True).fetch(url)
    notes,plan=deepcopy(NOTES),deepcopy(PLAN)
    for key in notes:
        for fact in notes[key]["facts"]:
            fact["id"]=doc["id"]
    for m in plan["wiring"]["modules"]:
        m["source"]=doc["id"]
    spec=c.route(deepcopy(RAW),BOARDS,{})
    contract=c.plan(plan,spec,notes)
    code=dict(app=APP,drivers={"U2":DRIVER})
    firmware=fw.make_sketch(spec,[DRIVER],APP)
    study=dict(documents={doc["id"]:doc},notes=notes)
    dummy=dict(fqbn=FQ,version=spec["version"],name="Unit-7",index_verified=True,
               chip="mock",mcu="mock",tools=[],cli="1",cli_sha256="a"*64,source_sha256="b"*64,
               elf_sha256=db.digest(b"fixture-elf"),image_sha256=db.digest(b"fixture-bin"),abi=fw.ABI,libraries=[])
    docs="本测试从不运行实际导入的硬件。\n"
    qa,pressure=fixture_report(0),fixture_report(1)
    for name,record in {"route":spec,"contract":contract,"design/wiring":contract["wiring"],
            "toolchain":dummy,"research":study,"code":code,"build/result":dummy,
            "build/qa":qa,"build/stress":pressure}.items():
        db.write(folder,name,record)
    for path,s in {"使用说明.md":docs,"验收报告.md":"测试用清单\n",
                 "models/functional.lua":SCRIPT,"models/stress.lua":SCRIPT+"-- stress\n",
                 "design/wiring.html":wires.render(contract["wiring"]),
                 **{"firmware/"+k:s for k,s in firmware.items()}}.items():
        db.save_text(folder,path,s)
    for ext in ("elf","bin"):
        (folder/("build/firmware."+ext)).write_bytes(("fixture-"+ext).encode())
    receipt=db.manifest(folder)
    db.write(folder,"receipt",receipt)
    j=Journal(folder,"test")
    j.data["kind"]="forge"
    rig=dict(qa=checks.slim(qa),stress=checks.slim(pressure),sha256=receipt["image"],passed=True,problems=[])
    cards=dict(plan=dict(contract=contract,board=spec,source=notes),code=code,docs=dict(text=docs),
               qa=dict(source=SCRIPT,results=rig["qa"]),stress=dict(source=SCRIPT+"-- stress\n",results=rig["stress"]),
               rig=rig,final=dict(sha256=rig["sha256"],receipt=db.fingerprint(receipt),
                                   review=dict(verdict="approve",fix={})))
    for k,obj in cards.items():
        j.stage("lead" if k in ("plan","final") else k,k,obj,"fixture")
        j.approve(k,"isolated test",file_changes=True)
    j.finish("completed","done")
    assert db.verified(folder)[0], db.verified(folder)[1]
    return folder,home,doc,j


def test_roundtrip_without_granting_trust(signed_fixture,tmp_path):
    folder,home,_,_=signed_fixture
    ids=db.publish(folder)
    assert len(ids)==2 and set(db.inventory(home)[0])==set(ids)
    assert ids==db.publish(folder)
    source=handover.export(folder,tmp_path/"source.zip")
    image=handover.export(folder,tmp_path/"target.zip",firmware=True)
    assert handover.compare(folder,image,firmware=True)["verified"]
    assert handover.compare(folder,source)["physical"] is False
    with zipfile.ZipFile(source) as z:
        assert set(z.namelist())=={handover.INDEX,*handover.CODE}
        assert b"private prompt" not in b"".join(z.read(f) for f in z.namelist())
    with pytest.raises(ValueError):
        handover.restore(image,tmp_path/"foreign")
    imported=handover.restore(source,tmp_path/"foreign")
    assert handover.received(imported) and not db.verified(imported)[0]
    assert not db.inventory(tmp_path/"foreign")[0]
    with pytest.raises(ValueError):
        db.publish(imported)
    (imported/"handover"/"models/stress.lua").write_text("mismatch")
    with pytest.raises(ValueError):
        handover.retest(imported)


@pytest.mark.parametrize("path",("build/result.json","build/firmware.bin","build/firmware.elf","build/qa.json",
    "build/stress.json","firmware/app.h","firmware/drivers.h","code.json","design/wiring.html","models/functional.lua",
    "models/stress.lua","使用说明.md","route.json","research.json","receipt.json","doc","extract","index","submission"))
def test_library_drops_stale_assets(signed_fixture,path):
    folder,home,doc,j=signed_fixture
    db.publish(folder)
    if path in ("doc","extract"):
        target=db.home_cache(home)/(doc["id"]+(".source" if path=="doc" else ".extract"))
    elif path=="index":
        target=next(db.library_path(home).glob("*/index.json"))
    elif path=="submission":
        target=j.root/"submissions"/j.data["cards"]["rig"]["file"]
    else:
        target=folder/path
    original=target.read_bytes()
    target.write_bytes(b"invalid")
    records,issues=db.inventory(home)
    assert not records and issues
    if path!="index":
        with pytest.raises(ValueError):
            db.publish(folder)
    target.write_bytes(original)
    assert len(db.inventory(home)[0])==2


@pytest.mark.parametrize("key",["plan","code","qa","stress","docs","rig","final"])
def test_self_consistent_changed_submission_still_disagrees_with_approved_files(signed_fixture,key):
    folder,home,_,j=signed_fixture
    db.publish(folder)
    item=j.data["cards"][key]
    path=j.root/"submissions"/item["file"]
    forged=json.loads(path.read_text("utf8"))
    if key=="final":
        forged["review"]["verdict"]="block"
    elif key=="rig":
        forged["passed"]=False
    elif key=="plan":
        forged["contract"]["design"]="changed"
    else:
        forged[dict(code="app",qa="source",stress="source",docs="text")[key]]+=" extra"
    path.write_text(json.dumps(forged),"utf8")
    item["sha"]=db.digest(path.read_bytes())
    db.save_json(j.index,j.data)
    assert not db.verified(folder)[0]
    assert not db.inventory(home)[0]


@pytest.mark.parametrize("name",["../elsewhere","/outside","folder\\bad","firmware.elf",".bench-team/x","project.json"])
def test_readonly_import_rejects_extras(signed_fixture,tmp_path,name):
    folder,_,_,_=signed_fixture
    path=handover.export(folder,tmp_path/"incoming.zip")
    with zipfile.ZipFile(path,"a") as z:
        z.writestr(name,b"content")
    with pytest.raises(ValueError):
        handover.restore(path,tmp_path/"other")
    assert not (tmp_path/"other").exists()


def test_changed_installed_variant_is_rejected(tmp_path,monkeypatch):
    monkeypatch.setattr(forge_sdk,"tools_home",lambda:tmp_path)
    name="variants/demo/variant.h"
    header=tmp_path/"forge/data/packages/arduino/hardware/samd/1.2.3"/name
    header.parent.mkdir(parents=True)
    header.write_bytes(b"#define PIN_WIRE_SDA (17u)")
    meta=dict(fqbn="arduino:samd:custom",variant="demo",source="https://downloads.arduino.cc/",
              pin_headers={name:db.digest(header.read_bytes())},version="1.2.3")
    assert next(iter(forge_sdk.pin_headers(meta).values()))["text"].endswith("(17u)")
    header.write_bytes(b"#define PIN_WIRE_SDA (18u)")
    with pytest.raises(ValueError,match="不符"):
        forge_sdk.pin_headers(meta)


def test_offline_coordinator_repair_and_review(tmp_path,monkeypatch):
    """Deterministic end-to-end tool contract, not an AI or compiler benchmark."""
    from lab import forge_team as team
    home=tmp_path/"home"
    folder=db.create(home,"需要一个未预置的外设；保留原始输入")
    url="https://www.ti.com/product/NEW872"
    monkeypatch.setattr(forge_sources,"_download",lambda url,hosts,**k:
                        (url,"text/html",b"<p>test mock NEW872 register and data byte order for software regression test, isolated</p>"))
    board=dict(BOARDS[FQ],fqbn=FQ,core="arduino:family",support="available",installed=False)
    meta=dict(board,chip="example",mcu="mock",index_verified=True,tools=[],cli="1",
              ram=4096,flash=65536,cli_sha256="a"*64,source_sha256="b"*64,source="https://downloads.arduino.cc/",
              elf_sha256=db.digest(b"fixture-elf"),image_sha256=db.digest(b"fixture-bin"),abi=fw.ABI,libraries=[],
              loaded=11,flash_used=11,static_ram=20,image="firmware.bin",elf="firmware.elf")
    monkeypatch.setattr(forge_sdk,"discover",lambda *a,**k:[board])
    monkeypatch.setattr(forge_sdk,"ensure",lambda *a,**k:meta)
    import threading
    first_played={name:threading.Event() for name in ("qa","stress")}
    builds=[]
    def build(spec,drivers,app,out,**kwargs):
        builds.append(1)
        for ext in ("elf","bin"):
            (out/("firmware."+ext)).write_bytes(("fixture-"+ext).encode())
        return meta,fw.make_sketch(spec,drivers,app)
    monkeypatch.setattr(fw,"compile_target",build)
    def model(path,meta,spec,script,**k):
        first_played["stress" if "stress" in script else "qa"].set()
        row=fixture_report(int("stress" in script))
        if "stress" in script and "corrected" not in script:
            row["passed"]=False
            row["failed"]=["synthetic failure"]
            row["cases"][0].update(passed=False,error="fixture",trace=[])
        return row
    monkeypatch.setattr(team.trial,"trial",model)
    calls=[]
    class MockLink:
        def connect(self,model):pass
        def close(self):pass
        def channel(self,key):
            class Msg:
                tid=key
                def chat(self,folder,model,message,history,img,send,notify,**kwargs):
                    calls.append(key)
                    def use(action,body="",name=""):
                        return send(dict(action=action,name=name,content=body if isinstance(body,str) else json.dumps(body)))
                    if key=="architect":
                        assert json.loads(use("discover",name="chip"))["rows"]==[board]
                        use("choose",RAW)
                    elif key.startswith("source"):
                        d=json.loads(use("fetch",name=url))
                        f=deepcopy(NOTES["U1"])
                        for item in f["facts"]: item.update(id=d["id"])
                        use("evidence",f)
                    elif key=="integration":
                        proposal=deepcopy(PLAN)
                        for m in proposal["wiring"]["modules"]:
                            m["source"]=db.body(folder,"research")["notes"][m["id"]]["facts"][0]["id"]
                        use("design",proposal)
                    elif key=="author_stress" and calls.count(key)>1:
                        use("amend",dict(patches=[dict(before="-- stress",after="-- corrected stress")]))
                    elif key.startswith("author"):
                        if key=="author_docs":
                            # Delivery of the manual is deliberately held back.
                            # Both models must run; approval still waits for the guide.
                            assert all(e.wait(15) for e in first_played.values())
                            assert "review_1" not in calls
                        use("source",dict(U2=DRIVER,app=APP,docs="测试指南 联电前先核对硬件，仅用于软件流程。"*30,
                                          qa=SCRIPT,stress=SCRIPT+"-- stress")[key.removeprefix("author_")])
                    else:
                        verdict=dict(verdict="approve",assessment="测试夹具检查了所有交接步骤",findings=["完整检查了假设"],field=["需要硬件和电源核验"],fix={})
                        if key=="review_1":
                            with pytest.raises(ValueError,match="台架未通过"):
                                use("review",verdict)
                            verdict.update(verdict="repair",fix={"stress":"保留原有覆盖范围并修正测试用例"})
                        use("review",verdict)
            return Msg()
    job=team.Forge(folder,"fixture",link=MockLink())
    outcome=job.run()
    assert outcome["status"]=="completed", (job.error,outcome.get("reason"))
    assert db.verified(folder)[0] and len(db.inventory(home)[0])==2
    assert len(builds)==1 and calls.count("author_stress")==2 and calls.count("author_app")==1
    assert any(v["kind"]=="return" for v in outcome["events"])


@pytest.mark.parametrize("budget,limit",[(None,400),(540,540),(900,900),(60,60)])
def test_explicit_deadline_for_silent_submission(tmp_path,monkeypatch,budget,limit):
    from lab import assistant
    from types import SimpleNamespace
    bot=assistant.Codex()
    bot.models=["simulation"]
    bot.allowed=True
    def rpc(method,params):
        if method=="thread/start":
            return dict(thread={"id":"one"},isolatedDynamicTools=True,modelProvider="openai")
        assert method=="turn/start"
        return dict(turn={"id":"reply"})
    def pending(deadline):
        assert deadline==100+limit
        raise TimeoutError("deadline checked")
    monkeypatch.setattr(assistant,"time",SimpleNamespace(monotonic=lambda:100))
    monkeypatch.setattr(bot,"_rpc",rpc)
    monkeypatch.setattr(bot,"_next",pending)
    with pytest.raises(TimeoutError,match="deadline checked"):
        bot.chat(tmp_path,"simulation","one","","",None,None,timeout=budget)


def test_large_catalogue_retrieves_early_driver_and_preferred_board():
    items={f"{i:024x}":dict(id=f"{i:024x}",kind="driver",part=f"DM-{i:04d}",
             board="Unit 10",fqbn="arduino:example:v1",version="1.0.1",period=2,
             links=["i2c"],driver="local",project="private") for i in range(537)}
    oldest=next(iter(items))
    other=f"{33:024x}"
    ranked=db.shortlist(items,request="这次用ＤＭ 0000，想读温度",preferred=other)
    assert [v["id"] for v in ranked["rows"][:2]]==[other,oldest]
    assert db.shortlist(items,query="dm-0000")["rows"][0]["id"]==oldest
    assert "private" not in str(ranked) and "local" not in str(ranked)
    seen=set()
    cursor=0
    while cursor is not None:
        page=db.shortlist(items,query="I²C",offset=cursor)
        assert page["total"]==537 and len(page["rows"])<=32
        seen.update(row["id"] for row in page["rows"])
        cursor=page["next_offset"]
    assert seen==set(items)
    assert not db.shortlist(items,query="UART")["rows"]
    for query in ("空白","_"*180):
        with pytest.raises(ValueError):db.shortlist(items,query=query)
