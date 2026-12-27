"""All measurements in this suite are synthetic temporary fixtures."""
import csv
import io
import json

import pytest

from lab.assembly import Model
from lab import field, review, pipeline
from lab.intake import catalogue
from lab.workspace import Workspace, save_json, read_json


def make(tmp_path,key):
    return pipeline.materialise(dict(title="测试空间",goal="检查软件分支"),catalogue(key),tmp_path)


def fixture(folder,edit=lambda r:None):
    f=field.template(folder)
    with f.open(encoding="utf-8-sig",newline="") as s:rows=list(csv.reader(s))
    for r in rows[1:]:
        assert r[-1]==""
        r[-1]=r[2]
    edit(rows)
    with f.open("w",encoding="utf-8-sig",newline="") as s:csv.writer(s).writerows(rows)
    return f


@pytest.mark.parametrize("op",["blank","nan","column","limit","delete","unknown"])
def test_reject_invalid_data(tmp_path,op):
    p=make(tmp_path,"filter")
    def mutate(r):
        if op=="blank":r[1][-1]=""
        if op=="nan":r[1][-1]="nan"
        if op=="limit":r[1][2]="-1000"
        if op=="column":r[0][1]="other"
        if op=="delete":r.pop()
        if op=="unknown":r[1][0]="other"
    with pytest.raises(ValueError):field.compare_file(p,fixture(p,mutate))
    assert not field.conclusion(p)[0]


def test_out_of_range(tmp_path):
    p=make(tmp_path,"filter")
    f=fixture(p,lambda r:r[1].__setitem__(-1,"1.11"))
    data=field.compare_file(p,f)
    assert not data["accepted"] and "超限" in field.describe(data)
    with pytest.raises(ValueError):field.record(p,data,"pcb","测试夹具",confirm=True)
    field.record(p,data,"pcb","合成异常数据")
    assert not field.conclusion(p)[0]


def test_software_alone_does_not_finish_physical_stage(tmp_path):
    p=make(tmp_path,"filter")
    assert pipeline.run_pipeline(p)["status"]=="verified"
    data=field.compare_file(p,fixture(p))
    field.record(p,data,"bb","软件生成的测试数据")
    assert not review.overview(p)["phases"][-1][1]
    with pytest.raises(ValueError,match="逐线"):field.record(p,data,"bb","测试夹具",True)
    m=Model(p)
    m.set_done("bb",m.active("bb"),True)
    with pytest.raises(ValueError):field.record(p,data,"pcb","测试夹具",True)
    field.record(p,data,"bb","模拟界面输入，仅限测试目录",True)
    assert "操作者" in field.conclusion(p)[1]
    assert review.overview(p)["verified"]==6
    m.set_done("bb",[m.active("bb")[0]],False)
    assert not field.conclusion(p)[0]
    (p/"bom.csv").write_bytes(b"different")
    assert not field.conclusion(p)[0]


def test_cannot_infer_swd_from_operator_input(tmp_path):
    p=make(tmp_path,"night")
    pipeline.run_pipeline(p)
    m=Model(p)
    m.set_done("bb",m.active("bb"),True)
    data=field.compare_file(p,fixture(p))
    assert data["accepted"]
    with pytest.raises(ValueError,match="心跳"):field.record(p,data,"bb","合成测试数据",True)
    assert not field.conclusion(p)[0]


def test_arbitrary_project_measurement_profile(tmp_path):
    p=pipeline.materialise(dict(title="测量",goal="记录外部低压仪器"),dict(target="study"),tmp_path)
    ws=Workspace(p)
    with pytest.raises(ValueError):field.template(p)
    plan=[dict(name="输入有效区间",unit="V",low=2.75,high=3.25)]
    ws.tool(dict(action="write",name="checks.json",content=json.dumps(plan)))
    data=field.compare_file(p,fixture(p))
    assert data["accepted"]
    field.record(p,data,"bb","模拟记录")
    assert not field.conclusion(p)[0]
    with pytest.raises(ValueError):ws.tool(dict(action="write",name="checks.json",content=json.dumps(plan+plan)))
    with pytest.raises(ValueError):ws.tool(dict(action="write",name="data/field-results.json",content="[]"))
