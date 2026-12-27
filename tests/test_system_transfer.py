import json
from unittest.mock import patch

import pytest

from lab import coupling,pipeline,systems,system_transfer as transfer
from lab.hardware import digest
from lab.intake import catalogue
from lab.workspace import read_json,save_json


@pytest.fixture()
def bundle(tmp_path,monkeypatch):
    monkeypatch.setenv("BENCHLAB_EDA","off")
    a,b=[pipeline.materialise(dict(title=key,goal="跨工作区交接"),catalogue(key),tmp_path) for key in ("loaded","filter")]
    members=[dict(id=a.name,role="分压侧",variant="pcb"),dict(id=b.name,role="测量侧",variant="bb")]
    record=systems.save(tmp_path,"低压接口","分压至低通，核对量程。",members)
    assert all(e["status"]=="verified" for e in systems.verify(tmp_path,record))
    coupling.save(tmp_path,record,coupling.simulate(tmp_path,record,"003.OUT","004"))
    folder=systems.pack(tmp_path,record)
    return record,folder,folder/transfer.INDEX


def assert_intact(home,original):
    assert systems.list_all(home)==[original]
    assert {p.name for p in (home/"projects").iterdir()}=={"003","004"}
    assert systems.inspect(home,original)["passed"]==2
    assert coupling.latest(home,original)[0]
    assert not list(home.glob("group-*"))


def test_complete_restore_and_rebuild(tmp_path,bundle):
    old,folder,file=bundle
    new=transfer.import_group(tmp_path,file)
    assert new["id"]!=old["id"] and new["imported_ids"]=={"003":"005","004":"006"}
    assert new["suggested"]==dict(source="005.OUT",sink="006")
    assert new["members"]==[dict(old["members"][0],id="005"),dict(old["members"][1],id="006")]
    state=systems.inspect(tmp_path,new)
    assert state["passed"]==0 and not any(row["field"] for row in state["rows"])
    assert not list((tmp_path/"projects/005").rglob("receipt.json"))
    assert all(e["status"]=="verified" for e in systems.verify(tmp_path,new))
    assert coupling.latest(tmp_path,new)==(None,"")
    sim=coupling.simulate(tmp_path,new,**new["suggested"])
    assert sim["tau_ms"]==pytest.approx(1.375)
    coupling.save(tmp_path,new,sim)
    assert coupling.latest(tmp_path,new)[0]["rows"]==coupling.latest(tmp_path,old)[0]["rows"]
    from_scratch=transfer.import_group(tmp_path/"新目录",file)
    assert from_scratch["members"]==old["members"]
    assert systems.inspect(tmp_path/"新目录",from_scratch)["passed"]==0


@pytest.mark.parametrize("issue",["missing","integrity","metadata","extra","unknown_id","duplicate",
                                 "port","path","wrong_version","broken_inner"])
def test_failure_never_registers_parts(tmp_path,bundle,issue):
    record,folder,file=bundle
    hashes=read_json(folder/"SHA256.json")
    block=folder/"004.zip"
    if issue=="missing":block.rename(folder/"moved.zip")
    elif issue=="integrity":block.write_bytes(b"invalid")
    elif issue=="metadata":(folder/"系统与联调.md").write_text("edited",encoding="utf8")
    elif issue=="extra":hashes["../outside"]="0"*64
    elif issue=="broken_inner":
        block.write_bytes(b"bad archive")
        hashes[block.name]=digest(block.read_bytes())
    else:
        spec=read_json(file)
        if issue=="unknown_id":spec["connection"]["sink"]="006"
        if issue=="duplicate":spec["members"][1]["id"]="003"
        if issue=="port":spec["connection"]["source"]="003.OTHER"
        if issue=="path":spec["members"][0]["id"]="../003"
        if issue=="wrong_version":spec["format"]="other"
        save_json(file,spec)
        hashes[file.name]=digest(file.read_bytes())
    save_json(folder/"SHA256.json",hashes)
    with pytest.raises(ValueError):transfer.import_group(tmp_path,file)
    assert_intact(tmp_path,record)


def test_rollback_after_save_failure(tmp_path,bundle):
    original,_,file=bundle
    def fail(*args):
        assert (tmp_path/"projects/005/project.json").exists()
        assert (tmp_path/"projects/006/project.json").exists()
        raise OSError("simulated disk issue")
    with patch.object(transfer,"save_json",fail),pytest.raises(OSError,match="disk issue"):
        transfer.import_group(tmp_path,file)
    assert_intact(tmp_path,original)


def test_cli_and_no_implicit_runs(tmp_path,bundle,monkeypatch,capsys):
    import bench
    original,_,file=bundle
    monkeypatch.setattr(bench,"HOME",tmp_path)
    with patch.object(systems,"verify",side_effect=AssertionError),patch.object(pipeline,"run_pipeline",side_effect=AssertionError):
        assert bench.main(["import-system",str(file)])==0
    output=json.loads(capsys.readouterr().out)
    assert output["mapping"]=={"003":"005","004":"006"} and not output["verified"]
    assert bench.main(["systems"])==0
    assert {item["id"] for item in json.loads(capsys.readouterr().out)}=={output["id"],original["id"]}
