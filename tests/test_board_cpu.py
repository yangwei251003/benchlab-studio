"""Opt-in, real cross compilation and execution. No developer account or hardware.

Set BENCHLAB_TEST_TARGETS to a comma-separated list or 'all'. A requested
dependency that is absent is an error, never reported as a successful test.
"""
import os
import zipfile

import pytest

from lab import blackbox, challenge, evidence, hardware
from lab.exchange import restore
from lab.io_plan import apply,confirm_io
from lab.io_trial import run_trial
from lab.pipeline import materialise,run_pipeline
from lab.review import export
from lab.target_image import load_elf
from lab.targets import BOARDS,board,project_board
from lab.target_tools import require
from lab.workspace import read_json,save_json

requested=os.getenv("BENCHLAB_TEST_TARGETS","")
selection=list(BOARDS) if requested=="all" else [k.strip() for k in requested.split(",") if k.strip()]

SOURCE='''#include "io.h"
static uint32_t mark=1201UL;
void control(uint32_t now,uint32_t in,Output *out) {
    out->leds=(in & IN_K) ? LED_STATUS : 0u;
    out->servo_us=(in & IN_SENSOR) ? 1750u : 0u;
    out->state=(uint8_t)io_raw();
    out->value=(uint16_t)(mark++ + now/90UL);
    io_line(out,0,io_online() ? "CONNECTED" : "NO BUS");
    io_line(out,1,(now/10UL)%2 ? "AAAAAAAAAAAAAAAA" : "BBBBBBBBBBBBBBBB");
    io_num(out,2,0,out->value);
    io_line(out,3,"COLD START 12345");
}
'''


@pytest.mark.parametrize("key",selection)
def test_actual_image_replay_and_handoff(key,tmp_path,monkeypatch):
    b=board(key)
    require(b)
    monkeypatch.setattr(hardware.Probe,"cli",lambda *args:pytest.fail("No probes in these tests"))
    p=materialise(dict(title="接口与镜像",goal="整机校核",equipment="常开按键"),
                  dict(name=b.name,target=key),tmp_path/"含 空格")
    apply(p,dict(raw_inputs=True,inputs=[dict(id="K",label="确认",kind="button",ms=30),
                dict(id="SENSOR",label="开集",kind="oc",active="high",ms=10)],
                servo=dict(id="POS",label="位置"),leds=[dict(id="STATUS",label="运行")],oled=True))
    assert confirm_io(p,complete=False).target==b
    code=p/"firmware/logic.c"
    code.write_text(SOURCE,encoding="utf8")
    save_json(p/"scenarios.json",[
        dict(name="极性与断屏",outages=[[1000,2100],[4010,5120]],steps=[
            [20,"K",dict(state=1,value=1202,leds="")],
            [10,"K SENSOR",dict(leds="STATUS",servo=1750,state=3)],
            [970,"",dict(servo=0,leds="",text="CONNECTED",online=True)],
            [1100,"SENSOR",dict(online=False,always=dict(servo=1750),text="NO BUS")],
            [1910,"K",dict(online=True)],[1110,"",dict(online=False)],
            [2090,"",dict(online=True,text="CONNECTED")]]),
        dict(name="缺屏重试",offline=True,steps=[
            [1830,"",dict(text="NO BUS",always=dict(online=False,servo=0,leds=""))]])])
    outcome=run_pipeline(p)
    assert outcome["status"]=="verified" and evidence.check(p)[0]
    assert hardware.current_build(p)
    meta=read_json(p/"build/result.json")
    image=(p/"build/app.bin").read_bytes()
    sim=read_json(p/"build/simulation.json")
    assert sim["target"]==key and sim["sha256"]==meta["sha256"]==hardware.digest(image)
    screen=sim["runs"][0]["display"]
    assert screen["recoveries"]==2 and screen["scans"]>=3 and screen["lit"]
    assert sim["runs"][1]["display"]["nacks"]>=2
    assert len(run_trial(p,[[1000,"K"]])["frames"])==100
    from lab.target_kit import package
    from pathlib import Path
    if b.legacy:
        with pytest.raises(ValueError,match="SWD"):package(p)
    else:
        first=package(p)
        path=Path(first["file"])
        assert package(p,path)==first
        assert package(p)["sha256"]==first["sha256"]
        with zipfile.ZipFile(path) as z:
            assert b.deliverable in z.namelist()
            assert all(not n.endswith((".elf",".py",".exe")) for n in z.namelist())
            assert (len(z.namelist())==7 if b.backend=="pio" else len(z.namelist())==3)
        raw=path.read_bytes()
        path.write_bytes(bytes([raw[0]^1])+raw[1:])
        with pytest.raises(ValueError,match="不同"):package(p,path)
        events={"skips":[[210,40]],"outages":[[120,500]]}
        trial=run_trial(p,[[1600,"K"]],False,events)
        assert trial["clock_ms"][21]==250 and not trial["offline"]
        assert trial["display"]["nacks"] and all(trial[k]==v for k,v in events.items())
    assert challenge.run(p)["status"]=="pass"
    assert not (p/"data/readback.json").exists()
    test=blackbox.evaluate(p,{"qa":[dict(name="错误断言",steps=[[120,"",dict(state=3)]])]})
    assert not test["ok"] and test["failures"][0]["detail"]
    assert "写入与心跳已读回" not in evidence.hardware_status(p)
    if not b.legacy:
        assert meta["ram_static"]>0
        with pytest.raises(ValueError):evidence.hardware_evidence(p,{})
        with pytest.raises(ValueError):
            load_elf(p/"build/app.elf",bytes([image[0]^1])+image[1:],b)
        for name in meta["files"]:
            f=p/"build"/name
            original=f.read_bytes()
            f.write_bytes(original+b"\1")
            assert not hardware.current_build(p) and not evidence.check(p)[0]
            f.write_bytes(original)
        assert hardware.current_build(p) and evidence.check(p)[0]
    kit=export(p)
    with zipfile.ZipFile(kit) as package:
        assert not any(x.endswith((".bin",".uf2",".hex",".elf")) for x in package.namelist())
    clone=restore(kit,tmp_path/"导入")
    assert project_board(clone)==b and not evidence.check(clone)[0]
    assert not (clone/"runtime").exists()
    assert run_pipeline(clone)["status"]=="verified"
    assert (clone/"build/app.bin").read_bytes()==image
    assert evidence.check(clone)[0]
    code.write_text(SOURCE.replace("mark=1201UL","mark=1202UL"),encoding="utf8")
    assert not hardware.current_build(p) and not evidence.check(p)[0] and not challenge.current(p)
    code.write_text(SOURCE.replace("mark=1201UL","mark=;"),encoding="utf8")
    with pytest.raises((ValueError,RuntimeError)):hardware.build(p)
    assert not evidence.check(p)[0] and (p/"build/app.bin").read_bytes()==image
