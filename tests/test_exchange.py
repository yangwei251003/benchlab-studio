"""Transfer must not import executable jobs, external paths, or passed status."""
import json
from pathlib import Path
import zipfile
import pytest
from lab import exchange, review, pipeline
from lab.hardware import digest
from lab.intake import catalogue
from lab.workspace import read_json

BRIEF=dict(title="独立交接",goal="转移项目")


@pytest.mark.parametrize("key",["filter","crossing","001","002"])
def test_handover_roundtrip(tmp_path,key):
    p=pipeline.materialise(BRIEF,catalogue(key),tmp_path)
    if key=="filter":pipeline.run_pipeline(p)
    package=review.export(p)
    copy=exchange.restore(package,tmp_path/"新用户 A")
    assert copy!=p
    assert not (copy/"build").exists()
    assert not (copy/"data/readback.json").exists()
    assert not (copy/"chat.json").exists()
    assert not any(read_json(copy/"inventory.json").values())
    assert not review.overview(copy)["valid"]
    assert (copy/"project.json").read_bytes()==(p/"project.json").read_bytes()
    if key=="filter":
        assert pipeline.run_pipeline(copy)["status"]=="verified"
        assert review.overview(copy)["valid"]
    if key=="002":assert (copy/"views/pcb-mesh.npz").exists()
    if key=="crossing":assert (copy/"firmware/pins.h").read_bytes()==(p/"firmware/pins.h").read_bytes()


@pytest.mark.parametrize("bad",["../outside.md","notes.exe","chat.json","firmware/start.c",
                         "data/readback.json","firmware/../bad.h","ABSENT","CORRUPT","DUPLICATE"])
def test_altered_archives_rejected_without_partial_project(tmp_path,bad):
    p=pipeline.materialise(BRIEF,catalogue("filter"),tmp_path)
    payload=exchange.inspect_package(review.export(p))
    if bad=="DUPLICATE":payload["PROJECT.JSON"]=payload["project.json"]
    elif bad not in ("ABSENT","CORRUPT"):payload[bad]=b"no"
    package=tmp_path/"modified.zip"
    with zipfile.ZipFile(package,"w") as z:
        hashes={k:digest(v) for k,v in payload.items()}
        if bad=="CORRUPT":payload["board.json"]+=b"x"
        for k,v in payload.items():z.writestr(k,v)
        if bad!="ABSENT":z.writestr("SHA256.json",json.dumps(hashes))
    with pytest.raises(ValueError):exchange.restore(package,tmp_path)
    assert list((tmp_path/"projects").iterdir())==[p]
    assert not list(tmp_path.rglob("outside.md"))
