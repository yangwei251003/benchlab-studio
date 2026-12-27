"""Exercise the 50-project boundary in a temporary workspace. Requires dev + ARM, no USB."""
from pathlib import Path
import argparse
import os
import sys
import tempfile
import time

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))


def experiment(home,render):
    from lab import coupling,systems,pipeline,system_transfer
    from lab.intake import catalogue
    from lab.review import overview
    from lab.workspace import read_json
    keys=["loaded","filter","night","crossing","lightmeter","blink","fanout","sensorport"]
    members=[]
    paths=[]
    started=time.monotonic()

    def checkpoint(message):
        print(f"{time.monotonic()-started:.2f}s",message,flush=True)

    for n in range(50):
        key=keys[n] if n<len(keys) else ["divider","loaded","filter","lowfilter"][n%4]
        plan=catalogue(key)
        if n>=len(keys):
            if plan["spec"]["type"]=="divider":plan["spec"]["top"]+=n*137
            else:plan["spec"]["r"]+=n*211
        p=pipeline.materialise(dict(title=f"实验单元 {n+1:02} · "+plan["name"],
                    goal="离线批量教学。按各自接线和参数独立验证。"),plan,home)
        paths.append(p)
        members.append(dict(id=p.name,role=plan["detail"],variant="bb" if n%2 else "pcb"))
    rec=systems.save(home,"五十个独立实验","规模测试。各单元分开使用，只有前两项参与数学联动。",members)
    state=systems.inspect(home,rec)
    assert state["known"]==50 and state["passed"]==0
    checkpoint("created 50 / 50 individually priced")
    events=systems.verify(home,rec)
    bad=[e for e in events if e["status"]!="verified"]
    assert not bad,bad
    ready=systems.inspect(home,rec)
    assert ready["passed"]==50 and all(not r["field"] for r in ready["rows"])
    checkpoint("50 software verifications / no field approvals")
    data=coupling.simulate(home,rec,paths[0].name+".OUT",paths[1].name)
    coupling.save(home,rec,data)
    assert abs(data["tau_ms"]-1.375)<1e-12
    board=paths[1]/"board.json"
    previous=board.read_bytes()
    try:
        board.write_text("{}",encoding="utf8")
        state=systems.inspect(home,rec)
        assert state["passed"]==49 and not state["rows"][1]["ok"]
        assert coupling.latest(home,rec)[0] is None
    finally:
        board.write_bytes(previous)
    pipeline.run_pipeline(paths[1])
    assert systems.inspect(home,rec)["passed"]==50
    coupling.save(home,rec,coupling.simulate(home,rec,paths[0].name+".OUT",paths[1].name))
    checkpoint("one changed board => 49 / repaired => 50")
    bundle=systems.pack(home,rec)
    assert len(read_json(bundle/"SHA256.json"))==53
    received=system_transfer.import_group(home,bundle/system_transfer.INDEX)
    state=systems.inspect(home,received)
    assert state["passed"]==0 and state["known"]==50
    assert len(set(rec["id"] for rec in members)&set(received["imported_ids"].values()))==0
    assert state["total"]==ready["total"] and len(systems.list_all(home))==2
    assert systems.inspect(home,rec)["passed"]==50
    checkpoint("50 distinct copies / same cost / 0 transferred approvals")
    assert all(e["status"]=="verified" for e in systems.verify(home,received))
    regenerated=coupling.simulate(home,received,**received["suggested"])
    assert regenerated["rows"]==data["rows"]
    assert all(overview(home/"projects"/key)["verified"]==5 for key in received["imported_ids"].values())
    checkpoint(f"50 reverified / {len(regenerated['rows'])} samples match")
    if render:
        import pymupdf
        path=systems.render_atlas(home,rec)
        with pymupdf.open(path) as pdf:
            assert len(pdf.get_toc())==len(pdf)
            starts=[]
            nlinks=0
            for page in pdf:
                assert page.get_fonts() and page.get_text().strip()
                links=page.get_links()
                nlinks+=len(links)
                assert all(k["kind"]==1 and 0<=k["page"]<len(pdf) for k in links)
                if page.number<13:
                    starts.extend(k["page"] for k in links if k["from"].y0>180)
            assert len(starts)==100 and starts==sorted(set(starts))
            for i,start in enumerate(starts):
                stop=starts[i+1] if i+1<len(starts) else len(pdf)
                for page in range(start,stop):
                    links=pdf[page].get_links()
                    assert links[0]["page"]==i//8 and links[1]["page"]==starts[i^1]
                    assert all(start<=k["page"]<stop for k in links[2:])
            checkpoint(f"100 assembly chapters / {len(pdf)} pages / {nlinks} checked internal links")
    checkpoint("PASS 50 independent projects / local checks without external EDA")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas",action="store_true",help="Also render and inspect the large PDF")
    args=parser.parse_args()
    (BASE/".check").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BASE/".check",prefix="scale-") as temp:
        os.environ["BENCHLAB_HOME"]=temp
        os.environ["BENCHLAB_EDA"]="off"
        experiment(Path(temp),args.atlas)
