"""From exercises to shareable evidence. No account, programmer or camera needed."""
from pathlib import Path
from zipfile import ZipFile
import json
import math

import pytest

from lab import config, evidence, pipeline, review, spec
from lab.assembly import Model
from lab.circuit import Circuit
from lab.fixture import analog, vectors_for
from lab.intake import (Conversation, SUGGESTIONS, catalogue, local_options,
                        estimates, classify, interpret)
from lab.lesson import EXERCISES, solve
from lab.workspace import Workspace, read_json, save_json
from lab.hardware import digest, current_build

BRIEF = dict(title="课程设计 甲组", goal="分阶段指示器", level="进阶", equipment="无现成器材", budget="100")


def custom():
    return spec.parse((config.BASE / "examples/four-stage.json").read_text(encoding="utf8"))


def project(home, key):
    return pipeline.materialise(BRIEF, catalogue(key), home)


@pytest.mark.parametrize("prompt,expected", [
    (EXERCISES[0], "270 Ω"), (EXERCISES[1],"159.15"), (EXERCISES[2],"3 V"),
    (EXERCISES[3],"5.4545 mA"), ("分压 5V 下臂 15k 上臂 10k", "3 V"),
    ("LED 正向压降 1.9V，电源 3.3V，电流 .5mA","3300 Ω"),
    ("12 V，2.2kΩ 求电流", "5.4545 mA")])
def test_answer_without_project(tmp_path,prompt,expected):
    session=Conversation(tmp_path)
    session.receive(prompt,"quick")
    assert expected in session.local()
    assert not list((tmp_path/"projects").iterdir())
    restored=Conversation(tmp_path,session.key)
    assert restored.data==session.data
    assert expected in session.data["answer"]["value"]
    with pytest.raises(ValueError):
        session.tool({"action":"brief","content":"{}"})


@pytest.mark.parametrize("text",["RC 低通电阻 100Ω", "LED 3.3 V、5 mA",
                                 "LED 3V、5V、5mA", "LED 5V 2V 2A","-5 V 100Ω 求电流"])
def test_missing_or_suspect_units(text):
    with pytest.raises(ValueError):
        solve(text)


@pytest.mark.parametrize("text",["给我一段普通话", "RC 高通 10k 100 nF", "1e3V 2Ω 求功率",
                                 "5–12V 加 2kΩ 求功率","两颗 LED 5V 2V 1mA","二阶滤波 10kΩ、100nF"])
def test_do_not_invent_solution(text):
    assert solve(text) is None


def test_decision_persists_and_needs_user(tmp_path):
    c=Conversation(tmp_path)
    c.receive("我要做一个交通灯，预算多少比较合适")
    assert c.data["mode"]=="project" and "手边的器材" in c.local()
    c.receive("已有 STM32F103C8 和 ST-Link，预算 70 元，入门")
    c.local()
    c=Conversation(tmp_path,c.key)
    a,b=c.data["choices"]
    assert {"host","link"} <= set(a["owned"])
    assert a["spec"]["input"]["kind"]=="button"
    assert b["spec"]["input"]["kind"]=="none"
    assert not list((tmp_path/"projects").iterdir())
    c.fields({"budget":"1"})
    assert not c.data["choices"]
    c.compare()
    assert "超预算" in c.data["choices"][0]["alert"]
    chosen=c.data["choices"][0]
    p=pipeline.materialise(dict(c.data["brief"],title="自选名称"), chosen,tmp_path)
    assert Model(p).report()["versions"]["pcb"]["needed"] == pytest.approx(chosen["price"]["pcb"])
    assert read_json(p/"project.json")["name"]=="自选名称"
    assert read_json(p/"decision.json")["brief"]["budget"]=="1"
    for action in ("write","deploy","select","verify"):
        with pytest.raises(ValueError): c.tool(dict(action=action))
    with pytest.raises(ValueError): c.tool(dict(action="brief",content="[]"))


def test_ai_proposals_pass_same_checks(tmp_path):
    session=Conversation(tmp_path)
    session.receive(SUGGESTIONS[0],"project")
    user_design=dict(name="四阶段时序",detail="实训指示灯",risk="不驱动机械部件",level="进阶",spec=custom())
    options=[user_design,{"recipe":"crossing"}]
    session.tool(dict(action="propose",content=json.dumps(options)))
    assert session.data["choices"][0]["spec"]==custom()
    assert not list((tmp_path/"projects").iterdir())
    for bad in [[user_design],[user_design,user_design],[{"recipe":"none"},user_design]]:
        with pytest.raises(ValueError):interpret(bad,BRIEF)
    assert session.data["choices"][0]["spec"]==custom()


@pytest.mark.parametrize("goal",["搭建 Arduino 光控台灯","做一个 DS18B20 温度记录仪","做个高通滤波板","开发超声波避障小车"])
def test_unsupported_project_does_not_borrow_unrelated_fixture(tmp_path,goal):
    assert classify(goal)=="project"
    b=dict(BRIEF,goal=goal)
    a,d=local_options(b)
    assert a["target"]==d["target"]=="study"  # Never turn unsupported goals into a default MCU.
    p=pipeline.materialise(b,a,tmp_path)
    assert pipeline.run_pipeline(p)["status"]=="partial"
    assert not evidence.check(p)[0]
    for op in ("simulate","deploy","build","monitor","probe"):
        with pytest.raises(ValueError):Workspace(p).software(op)


@pytest.mark.parametrize("mutation",[
    lambda c:c["outputs"][1].update(pin="PA3"),
    lambda c:c["outputs"][2].update(pin="PA13"),
    lambda c:c["input"].update(kind="pot",pin="PB5"),
    lambda c:c["states"][1].update(goto=0),
    lambda c:c["states"][0].update(on=[0,0]),
    lambda c:c["states"][0].update(value=True),
    lambda c:c["states"][3].update(when="below"),
    lambda c:c["states"][2].update(value=103),
    lambda c:c["states"][1].update(on=[9]),
    lambda c:c["outputs"][0].update(label="<svg>"),
    lambda c:c.update(device="ESP32"),
    lambda c:c.update(version=True),
    lambda c:c.update(execute="x"),
    lambda c:[s.update(value=60000) for s in c["states"] if s["when"]=="after"]])
def test_validate_before_generation(mutation):
    c=custom()
    mutation(c)
    with pytest.raises(ValueError):spec.validate(c)


def test_import_strict_schema():
    with pytest.raises(ValueError,match="重复"):
        spec.parse('{"version":1,"type":"rc","r":1000,"r":1100,"nf":10}')
    with pytest.raises(ValueError):
        spec.parse(" "*32001)


@pytest.mark.parametrize("key",list(spec.examples()))
def test_electrical_and_executable_matrix(tmp_path,key):
    p=project(tmp_path,key)
    conf=read_json(p/"circuit.json")
    m=pipeline.validate_consistency(p)
    assert min(m.report()["wire_steps"].values())>0
    assert pipeline.run_pipeline(p)["status"]=="verified"
    result=read_json(p/"build/simulation.json")
    if conf["type"]=="controller":
        assert current_build(p)
        assert len(result["frames"])==len(vectors_for(conf))
        assert result["events"][0]["state"]==result["events"][-1]["state"]==0
        if conf["input"]["kind"] in ("pot","light"):
            assert "ADC 超时熄灯" in result["cases"]
    elif conf["type"]=="harness":
        assert not (p/"firmware").exists()
        assert result["pairs"]==(66 if key=="fanout" else 28)
        assert len(result["faults"])==(18 if key=="fanout" else 14)
    elif conf["type"]=="divider":
        assert result["vout"]==pytest.approx(1.875 if conf["load"] else 3)
        assert result["residual_A"]<1e-12
        assert len(result["frames"])==101
    else:
        assert not (p/"firmware").exists()
        assert result["fc"]==pytest.approx(1/(2*math.pi*conf["nf"]*1e-9*conf["r"]))
        assert result["max_error"]<1e-8
        assert len(result["frames"])==501
    status=review.overview(p)
    assert status["valid"] and status["verified"]==5
    assert status["phases"][-1][1] is False
    assert evidence.hardware_status(p)=="未实测"


def test_cross_port_custom_behaviour_and_hand_off(tmp_path):
    conf=custom()
    p=pipeline.materialise(BRIEF,dict(name="自定义",spec=conf),tmp_path)
    assert pipeline.run_pipeline(p)["status"]=="verified"
    data=read_json(p/"build/simulation.json")
    assert [e["mask"] for e in data["events"]]==[0,1,3,7,8,0]
    assert len(data["frames"])==1+17+120+65+84+13
    model=Model(p)
    assert {"PA3","PB8","PA6","PB0","PB11"} <= set(Circuit(conf).pins)
    for v in ("bb","pcb"):
        assert all("host:"+pin in model.relation[v][1] for pin in Circuit(conf).pins)
    ws=Workspace(p)
    ws.record("我","PRIVATE_SENTINEL")
    for filename in ("backups/flash.bin","photos/photo.png","data/a.txt","chat-old.json"):
        f=p/filename
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(b"PRIVATE_SENTINEL")
    review.observe(p,"PRIVATE_SENTINEL")
    assert evidence.check(p)[0]
    with ZipFile(review.export(p)) as z:
        files=json.loads(z.read("SHA256.json"))
        assert {"firmware/pins.h","materials/bb.csv","materials/pcb.csv","build/trace.csv","circuit.json","design/board.epcb2"} <= set(files)
        assert set(z.namelist())==set(files)|{"SHA256.json"}
        for name,h in files.items():
            assert b"PRIVATE_SENTINEL" not in z.read(name)
            assert h==digest(z.read(name))


def test_forged_success_and_modified_files(tmp_path):
    p=project(tmp_path,"night")
    save_json(p/"build/workflow.json",{"status":"verified"})
    assert not review.overview(p)["valid"]
    pipeline.run_pipeline(p)
    for name in ("project.json","circuit.json","board.json","assembly.json","prices.json","bom.csv",
                 "firmware/pins.h","firmware/main.c","design/board.epcb2","design/netlist.json",
                 "build/trace.csv","build/simulation.json","build/app.bin","build/app.hex","build/app.elf"):
        f=p/name
        orig=f.read_bytes()
        f.write_bytes(orig+b" ")
        assert not evidence.check(p)[0], name
        f.write_bytes(orig)
        assert evidence.check(p)[0]
    (p/"firmware/pins.h").write_text("#define LED1 GPIOA, 3u",encoding="utf8")
    with pytest.raises(ValueError,match="pins.h"):Workspace(p).software("build")
    with pytest.raises(ValueError,match="pins.h"):pipeline.run_pipeline(p)
    assert not evidence.check(p)[0]
    assert review.overview(p)["error"]
    with ZipFile(review.export(p)) as z:
        assert "build/receipt.json" not in z.namelist()


def test_missing_plugin_recovers_in_place(tmp_path,monkeypatch):
    p=project(tmp_path,"crossing")
    content=(p/"decision.json").read_bytes()
    with monkeypatch.context() as sub:
        sub.setattr(pipeline,"available",lambda module:False)
        with pytest.raises(RuntimeError,match="install.cmd full"):pipeline.run_pipeline(p)
    s=review.overview(p)
    assert not s["valid"] and s["verified"]==4
    assert "Unicorn" in s["error"]
    assert "579" in Workspace(p).software("simulate")
    assert (p/"decision.json").read_bytes()==content
    assert review.overview(p)["valid"]


def test_device_operations_fail_closed(tmp_path):
    p=project(tmp_path,"crossing")
    info=read_json(p/"project.json")
    ws=Workspace(p)
    with pytest.raises(ValueError):ws.software("deploy")
    save_json(p/"project.json",dict(info,target=spec.DEVICE+"-wrong"))
    for op in ("monitor","probe","deploy","build","verify","simulate"):
        with pytest.raises(ValueError):Workspace(p).software(op)


@pytest.mark.parametrize("key",["001","002"])
def test_number_independent_copy(tmp_path,key):
    folder=project(tmp_path,key)
    assert folder.name!=key
    assert Model(folder).report()["wire_steps"]["bb"]=={"001":16,"002":84}[key]
    assert read_json(folder/"project.json")["name"]==BRIEF["title"]
    assert not (folder/"build").exists()
    assert Workspace(folder).info["kind"]=={"001":"tag","002":"agv"}[key]


def test_workspace_restart_does_not_reset_examples(tmp_path):
    config.seed(tmp_path)
    f=tmp_path/"projects/001/project.json"
    save_json(f,dict(read_json(f),name="个人修改"))
    config.seed(tmp_path)
    assert read_json(f)["name"]=="个人修改"
    assert not any(read_json(tmp_path/"projects/002/inventory.json").values())


@pytest.mark.parametrize("request_text,expected,answer",[
    ("RC 低通 22 kΩ 470 nF",dict(version=1,type="rc",r=22000,nf=470),"15.392 Hz"),
    ("分压 3.3V 下臂 15kΩ 上臂 20kΩ",dict(version=1,type="divider",mv=3300,top=20000,bottom=15000,load=0),"1.4143 V"),
    ("分压 5V，上臂 10kΩ，下臂 15kΩ，负载 10kΩ",dict(version=1,type="divider",mv=5000,top=10000,bottom=15000,load=10000),"1.875 V"),
    ("带载分压，负载电阻 10kΩ，上臂 10kΩ，下臂 15kΩ，输入 3.3 V",dict(version=1,type="divider",mv=3300,top=10000,bottom=15000,load=10000),"1.2375 V"),
])
def test_preserve_task_component_values(tmp_path,request_text,expected,answer):
    c=Conversation(tmp_path)
    c.receive(request_text,"quick")
    assert answer in c.local()
    assert c.data["answer"]["circuit"]==expected
    assert not list((tmp_path/"projects").iterdir())
    c.fields(dict(goal=request_text,equipment="无",budget="80",level="入门"))
    c.compare()
    first,second=c.data["choices"]
    assert first["spec"]==expected and second["spec"]!=expected
    assert answer.split()[0] in first["detail"]
    p=pipeline.materialise(dict(c.data["brief"],title="沿用题值"),first,tmp_path)
    assert read_json(p/"circuit.json")==expected
    assert pipeline.run_pipeline(p)["status"]=="verified"


def test_unclear_or_unrepresentable_load_is_not_invented(tmp_path):
    with pytest.raises(ValueError,match="带载分压"):
        solve("5 V 带载分压 10 kΩ 15 kΩ")
    with pytest.raises(ValueError,match="上臂"):
        solve("5 V 带载分压 10 kΩ 15 kΩ 20 kΩ")
    c=Conversation(tmp_path)
    c.fields(dict(goal="RC 低通 81 Ω 5 nF",equipment="无",budget="80",level="入门"))
    c.compare()
    assert all("参考参数" in x["risk"] for x in c.data["choices"])
