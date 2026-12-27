from pathlib import Path
import pytest

from lab import systems, pipeline, exchange, review
from lab.intake import catalogue
from lab.lesson import solve
from lab.workspace import read_json


@pytest.mark.parametrize("question,indexes",[
    ("真值表 Y = (A & !B) | C",[1,3,4,5,7]),
    ("求 Y = A⊕B 的真值表",[1,2]),
    ("F = A | B & C",[3,4,5,6,7]),
    ("逻辑表达式 Y = !!A",[1]),
    ("Y= A & !A",[]),
    ("真值表 A | !A",[0,1])
])
def test_logic(question,indexes):
    answer=solve(question)
    assert [i for i,r in enumerate(answer.table[1:]) if r[-1]]==indexes
    assert "| ---" in answer.markdown()


@pytest.mark.parametrize("bad",["Y=AB","Y=(!A","Y=Y|Z","Y=A&B&C&D&E&F&G","Y=F()","Y=A&B|"])
def test_bad_logic(bad):
    with pytest.raises(ValueError):solve(bad)


def test_independent_results_and_recovery(tmp_path):
    def make(key):
        return pipeline.materialise(dict(title=key,goal="独立测试"),catalogue(key),tmp_path)
    a,b=make("divider"),make("filter")
    m1=dict(id=a.name,variant="bb",role="直流通道")
    m2=dict(id=b.name,variant="pcb",role="阶跃通道")
    for bad in ([],[m1],[m1,m1],[m1,dict(m2,id="../B")],[m1,dict(m2,variant="other")]):
        with pytest.raises(ValueError):systems.save(tmp_path,"系统","接口低压",bad)
    spec=systems.save(tmp_path,"前端","分开测量，各自核对参考地。",[m1,m2])
    assert systems.list_all(tmp_path)==[spec]
    file=a/"board.json"
    content=file.read_bytes()
    file.write_bytes(b"broken")
    results=systems.verify(tmp_path,spec)
    assert [x["status"] for x in results]==["failed","verified"]
    assert systems.inspect(tmp_path,spec)["passed"]==1
    file.write_bytes(content)
    assert pipeline.run_pipeline(a)["status"]=="verified"
    state=systems.inspect(tmp_path,spec)
    assert state["passed"]==2 and state["known"]==2
    assert not any(r["field"] for r in state["rows"])
    assert state["total"][0]==pytest.approx(sum(i["money"][0] for i in state["rows"]))
    path=systems.pack(tmp_path,spec)
    assert set(read_json(path/"SHA256.json"))=={"003.zip","004.zip","系统清单.json","系统与联调.md"}
    for k in ("003","004"):
        assert not review.overview(exchange.restore(path/(k+".zip"),tmp_path))["valid"]
    saved=systems.save(tmp_path,"版本二","未验证组合接口。",[m2,m1],spec["id"])
    assert saved["id"]==spec["id"] and len(systems.list_all(tmp_path))==1
    assert list((tmp_path/"systems/revisions").glob("*.json"))


def test_two_project_loading_and_invalidation(tmp_path,monkeypatch):
    import math
    import csv
    from lab import coupling
    monkeypatch.setenv("BENCHLAB_EDA","off")
    a,b=[pipeline.materialise(dict(title=key,goal="联动仿真"),catalogue(key),tmp_path) for key in ("loaded","filter")]
    members=[dict(id=p.name,variant="bb",role=p.name) for p in (a,b)]
    record=systems.save(tmp_path,"电压缓冲观察","分压至低通，只在模型中施加阶跃。",members)
    with pytest.raises(ValueError):coupling.simulate(tmp_path,record,"003.OUT","004")
    systems.verify(tmp_path,record)
    data=coupling.simulate(tmp_path,record,"003.OUT","004")
    assert data["rs_ohm"]==pytest.approx(3750)
    assert data["tau_ms"]==pytest.approx(1.375)
    assert data["rows"][0][1:]==pytest.approx([1.875,0])
    assert data["high_V"]==pytest.approx(1.875*(1-math.exp(-5)))
    assert data["rows"][-1][0]==pytest.approx(1.375*5)
    with pytest.raises(ValueError):coupling.simulate(tmp_path,record,"004.OUT","003")
    coupling.save(tmp_path,record,data)
    assert coupling.latest(tmp_path,record)[0]["binding"]==data["binding"]
    bundle=systems.pack(tmp_path,record)
    assert "联动仿真.csv" in read_json(bundle/"SHA256.json")
    with (bundle/"联动仿真.csv").open(encoding="utf-8-sig") as f:
        samples=list(csv.reader(f))
    assert len(samples)==len(data["rows"])+1 and samples[0][-1]=="capacitor_V"
    assert "1.375 ms" in (bundle/"系统与联调.md").read_text(encoding="utf8")
    original=(b/"board.json").read_bytes()
    (b/"board.json").write_bytes(b"{}")
    assert coupling.latest(tmp_path,record)[0] is None
    with pytest.raises(ValueError):coupling.save(tmp_path,record,data)
    (b/"board.json").write_bytes(original)
    record=systems.save(tmp_path,"变更分工","接口条件或选用版型改变",members,record["id"])
    assert "过期" in coupling.latest(tmp_path,record)[1]
    with pytest.raises(ValueError):coupling.save(tmp_path,record,data)
    assert not (systems.pack(tmp_path,record)/"联动仿真.csv").exists()


@pytest.mark.parametrize("tau",[0.0001,.01,1,1000,10000])
def test_exact_step_and_falling_edge(tau):
    import math
    from lab.coupling import response
    data,zoom=response([[0,0],[10,3.3],[20,0]],tau,30)
    assert zoom[0]==10
    assert max(x[2] for x in data)==pytest.approx(3.3*(-math.expm1(-10/tau)))
    assert data[-1][2]==pytest.approx(3.3*(-math.expm1(-10/tau))*math.exp(-10/tau))
    assert all(data[i+1][0]>r[0] for i,r in enumerate(data[:-1]))
