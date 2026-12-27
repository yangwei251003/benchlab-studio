from copy import deepcopy
from pathlib import Path
import json

import pytest

from lab.config import BASE
from lab.spec import parse,validate
from lab.harness import sample,verify
from lab.pipeline import materialise,run_pipeline,validate_consistency
from lab.intake import Conversation,catalogue
from lab.review import overview,export
from lab.field import checks
from lab.exchange import restore
from lab.workspace import Workspace


def test_editable_carrier_and_fault_coverage(tmp_path):
    c=Conversation(tmp_path)
    c.receive("做一个三模块转接板，从零开始，预算 150 元，进阶")
    c.local()
    assert c.data["mode"]=="project"
    a,b=c.data["choices"]
    assert a["recipe"]=="fanout" and b["recipe"]=="sensorport"
    assert parse((BASE/"examples/module-carrier.json").read_text(encoding="utf8"))==a["spec"]
    folder=materialise(dict(title="模块转接",goal="I2C 接口转接"),a,tmp_path)
    m=validate_consistency(folder)
    assert m.relation["bb"][0]["A7"]=="SCL"
    assert m.relation["pcb"][1]["u1:PB6"]=="SCL"
    assert {m.pads[h] for h in ("A7","B7","C7")}=={"J3.1","J3.2","J3.3"}
    table=verify(sample(),m)
    assert (table["pairs"],table["connected"],table["demand"])==(66,12,38)
    assert [r[2] for r in table["faults"]]==[2]*12+[9]*6
    assert len(checks(folder))==5
    for op in ("build","deploy","probe","monitor"):
        with pytest.raises(ValueError):Workspace(folder).software(op)
    assert run_pipeline(folder)["status"]=="verified"
    assert (folder/"build/trace.csv").read_text(encoding="utf-8-sig").count("\n")==19
    backup=export(folder)
    restored=restore(backup,tmp_path)
    assert not overview(restored)["valid"]
    assert run_pipeline(restored)["status"]=="verified"


def test_user_fanout_crosses_many_pins(tmp_path,monkeypatch):
    d=sample(False)
    d["modules"]=[deepcopy(d["modules"][min(i,1)]) for i in range(5)]
    for i,m in enumerate(d["modules"]):
        m.update(name=f"自定义{i}",model=f"实验模块{i}",role="并行输入教学")
        m["pins"]=m["pins"][:2]+[[f"D{k}",f"DATA{k}","in" if i else "out"] for k in range(8)]
    monkeypatch.setenv("BENCHLAB_EDA","off")
    p=materialise(dict(title="五模块并行数据",goal="验证自定义电路"),dict(spec=d),tmp_path)
    m=validate_consistency(p)
    table=verify(d,m)
    assert table["pairs"]==1225 and table["connected"]==100
    assert len(table["faults"])==95
    assert run_pipeline(p)["status"]=="verified"
    assert all(len(m.active(v))==50 for v in ("bb","pcb"))
    m.relation["bb"][1]["u1:D0"]="DATA1"
    with pytest.raises(ValueError,match="端点"):verify(d,m)


@pytest.mark.parametrize("change,notice",[
    (lambda m:m[0].update(mv=5000),"电压"),
    (lambda m:m[1].update(mv=5000),"电压"),
    (lambda m:m[1]["pins"][0].__setitem__(0,"VCC"),"电源引脚"),
    (lambda m:m[1]["pins"][1].__setitem__(2,"source"),"供电端"),
    (lambda m:m[2].update(ma=80),"预算"),
    (lambda m:m[2].update(name=m[1]["name"]),"短名重复"),
    (lambda m:m[1]["pins"][2].__setitem__(2,"out"),"方向冲突"),
    (lambda m:m[0]["pins"][3].__setitem__(0,"PB6"),"重复"),
    (lambda m:m[0]["pins"].append(["PA2","TX","out"]),"只有一个"),
    (lambda m:m[1].update(lo=33,hi=1),"单价"),
    (lambda m:m[2].update(hi=float("nan")),"单价"),
    (lambda m:m[0].update(model="@formula"),"单行说明"),
])
def test_invalid_modules_rejected(change,notice):
    orig=sample()
    change(orig["modules"])
    with pytest.raises(ValueError,match=notice):validate(orig)
