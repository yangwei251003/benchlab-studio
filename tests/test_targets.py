"""Target-neutral planning checks. No connected hardware, credentials or compilers required."""
from pathlib import Path
import json
import struct

import pytest

from lab import selection, target_tools
from lab.hardware import Probe
from lab.intake import Conversation, interpret, local_options, search_parts
from lab.io_firmware import header
from lab.io_fixture import disconnections, validate
from lab.io_plan import apply, confirm_io, instructions, normalize
from lab.pipeline import materialise
from lab.target_image import check_hex, esp_segments, load_elf, uf2
from lab.targets import BOARDS, C3, MEGA, PICO, UNO, board, project_board
from lab.workspace import Workspace, read_json, save_json

BRIEF=dict(goal="整机接口验证",title="新板卡 调试",equipment="无",level="挑战",budget="250")


def plan(key,n=1,lights=1):
    return dict(target=key,inputs=[dict(id="K"+str(i),kind="button",label="输入"+str(i)) for i in range(n)],
                leds=[dict(id="L"+str(i),label="提示"+str(i)) for i in range(lights)],oled=True)


def project(tmp_path,key,**kw):
    return materialise(BRIEF,dict(name="独立测试",target=key,**kw),tmp_path)


@pytest.mark.parametrize("key",list(BOARDS))
def test_profile_wires_and_firmware_match(key,tmp_path):
    b=board(key)
    p=project(tmp_path,key)
    raw=plan(key,2)
    raw.update(servo=dict(id="POS",label="位置"),raw_inputs=True)
    apply(p,raw)
    schema=confirm_io(p,complete=False)
    assert project_board(p)==b==schema.target
    d=schema.spec
    assert normalize(d)==d
    assert [i["pin"] for i in d["inputs"]]==list(b.pins[:2])
    assert d["leds"][0]["pin"]==b.lamps[0] and d["servo"]["pin"]==b.pwm
    doc=instructions(schema)
    for pin in (*b.pins[:2],b.lamps[0],b.pwm,b.scl,b.sda):
        assert pin in doc
    h=header(d)
    assert h==(p/"firmware/io.h").read_text(encoding="utf8")
    assert all(q in h for q in ("IN_K0","IN_K1","LED_L0"))
    if not b.legacy:
        assert b.deliverable in doc and b.tool in doc
        assert "ST-Link" not in doc and "PB6" not in doc and "PA0" not in doc
        assert ("5 V 兼容版" in doc)==(b.rail=="5V")
        assert f"IO_SDA {b.number(b.sda)}" in h and f"IO_PWM {b.number(b.pwm)}" in h
        assert b.name in Workspace(p).tool(dict(action="io_help"))
        for op in ("probe","monitor","deploy"):
            with pytest.raises(ValueError,match="ST-Link"):Workspace(p).software(op)
        with pytest.raises((RuntimeError,ValueError),match="SWD"):
            Probe().deploy(p,object(),lambda _:None)
    (p/"firmware/io.h").write_text(h.replace("IN_K0","CHANGED"),encoding="utf8")
    with pytest.raises(ValueError,match="io.h"):confirm_io(p,complete=False)


@pytest.mark.parametrize("key",list(BOARDS))
def test_resources_match_layout(key):
    b=board(key)
    for n in range(1,b.maximum+2):
        for lights in range(len(b.lamps)+2):
            req=dict(inputs=n,leds=lights,oled=True)
            raw=plan(key,n,lights)
            if selection.conflicts(b,req):
                with pytest.raises(ValueError):normalize(raw)
            else:
                assert len(normalize(raw)["inputs"])==n
                info=selection.allocation(b,req)
                assert info["columns"]<=63 and info["min_mA"]<=100
                assert info["max_leds_for_inputs"]>=lights and info["max_inputs_for_leds"]>=n
    contact=plan(key)
    for pin in (b.scl,b.sda,b.lamps[0],"SWCLK","USB","GND"):
        contact["inputs"][0]["pin"]=pin
        with pytest.raises(ValueError):normalize(contact)
    if not b.bridge:
        with pytest.raises(ValueError,match="HX711"):normalize(dict(plan(key),hx711={}))


def test_avr_esp_reserved_pins_and_voltage():
    assert [UNO.number(x) for x in UNO.pins]==[2,3,4,5,6,7,14,15,16,17]
    assert (UNO.number(UNO.scl),UNO.number(UNO.sda))==(19,18)
    assert MEGA.pwm=="D11" and MEGA.scl=="D21" and MEGA.sda=="D20"
    all_pins={C3.number(pin) for pin in (*C3.pins,*C3.lamps,C3.pwm,C3.scl,C3.sda)}
    assert all_pins=={0,1,3,4,5,6,7,10}
    motor=dict(id="AX",label="位置")
    assert selection.conflicts(C3,dict(inputs=4,servo=True))
    with pytest.raises(ValueError):normalize(dict(plan("c3",4),servo=motor))
    d=normalize(dict(plan("c3",3),servo=motor))
    assert C3.pwm not in [i["pin"] for i in d["inputs"]]
    with pytest.raises(ValueError):normalize(dict(plan("c3"),leds=plan("uno",1,4)["leds"]))
    with pytest.raises(ValueError):normalize(dict(plan("uno"),inputs=[dict(id="K",label="键",kind="button",pin="GP1")]))


@pytest.mark.parametrize("bad",[None,False,0,[],{},["uno"],"FOO","../pico","pico2","mega:custom"])
def test_no_unknown_fallback(bad):
    with pytest.raises(ValueError):board(bad)


@pytest.mark.parametrize("bad",[dict(inputs=True),dict(voltage="12V"),dict(prefer="any"),dict(unsupported=None),
    dict(leds=-2),dict(oled="true"),dict(swd=1),dict(ram=1.5),dict(cmd="pio run"),[],False])
def test_needs_strict(bad):
    with pytest.raises(ValueError):selection.resolve("auto",bad)


def test_board_solver_reports_alternatives(monkeypatch):
    monkeypatch.setattr(selection,"missing",lambda b:[])
    def pick(**kw):return selection.resolve("auto",kw)["target"]
    assert pick(voltage="5V",inputs=4,leds=2)=="uno"
    assert pick(voltage="5V",inputs=13)=="mega"
    assert pick(voltage="3V3",inputs=15)=="pico"
    assert pick(voltage="3V3",prefer="c3",inputs=3,oled=True)=="c3"
    assert pick(hx711=True)=="f103" and pick(swd=True)=="f103"
    assert pick(inputs=12,voltage="5V",ram=4000)=="mega"
    assert pick(inputs=4,voltage="5V",prefer="pico")=="uno"
    for req in (dict(unsupported=["I²S"]),dict(hx711=True,voltage="5V"),dict(inputs=17),dict(ram=2**24)):
        with pytest.raises(ValueError):selection.resolve("auto",req)
    with pytest.raises(ValueError,match="保持输入不变最多 3 灯"):
        selection.resolve("mega",dict(voltage="5V",inputs=15,leds=4,oled=True))
    rows=selection.compare({"inputs":14})
    assert all(not any(str(Path.home()) in str(z) for z in r.values()) for r in rows)


def test_frozen_plan_cannot_be_downgraded(tmp_path):
    p=project(tmp_path,"uno",needs=dict(inputs=3,oled=True,leds=2,voltage="5V"))
    with pytest.raises(ValueError,match="至少需"):apply(p,plan("uno",2,1))
    with pytest.raises(ValueError,match="锁定"):apply(p,plan("pico",3,2))
    assert not (p/"io.json").exists()
    apply(p,plan("uno",3,2))
    data=read_json(p/"io.json")
    save_json(p/"io.json",dict(data,target="pico"))
    with pytest.raises(ValueError,match="不同"):project_board(p)
    save_json(p/"io.json",data)
    save_json(p/"decision.json",dict(chosen=dict(target="f103")))
    with pytest.raises(ValueError,match="不符"):project_board(p)
    info=read_json(p/"project.json")
    save_json(p/"project.json",dict(info,board="unknown"))
    with pytest.raises(ValueError):project_board(p)


def test_quick_and_project_decisions(tmp_path, monkeypatch):
    monkeypatch.setattr(selection,"missing",lambda b:[])
    c=Conversation(tmp_path)
    rows=json.loads(c.tool(dict(action="boards",content='{"inputs":13,"voltage":"5V"}')))
    assert rows[0]["target"]=="mega"
    assert not list((tmp_path/"projects").iterdir())
    assert any("RP2040" in k for k in search_parts("RP2040 引脚"))
    assert any("ESP32-C3" in k for k in search_parts("ESP32-C3"))
    assert local_options(dict(BRIEF,goal="做一台 13 路按钮开关，5 V 逻辑"))[0]["target"]=="mega"
    assert local_options(dict(BRIEF,goal="用 Pico 按键驱动指示灯"))[0]["target"]=="pico"
    assert all(x["target"]=="study" for x in local_options(dict(BRIEF,goal="做一个 30 路输入控制器")))
    item=dict(name="一",level="挑战",detail="说明",risk="未实测",target="auto",
              needs=dict(voltage="3V3",inputs=13,oled=True))
    assert interpret([item,dict(item,name="二",target="pico")],BRIEF)[0]["target"]=="pico"
    with pytest.raises(ValueError):interpret([item,dict(item,name="二",target="unknown")],BRIEF)


def test_no_inherited_unsafe_commands(tmp_path,monkeypatch):
    for var in ("BENCHLAB_PICO_SDK","BENCHLAB_AVR8JS","BENCHLAB_ARDUINO_CLI","BENCHLAB_PIO"):
        monkeypatch.setenv(var,"relative/command")
    for b in (PICO,UNO,MEGA,C3):
        with pytest.raises(ValueError,match="重新检测"):target_tools.require(b)


@pytest.mark.parametrize("outages",[[], [[1,20]], [[0,0]], [[20,30]], [[10,20],[0,10]], [[True,10]], "1"])
def test_outage_bounds(outages):
    d=normalize(plan("uno"))
    case=dict(name="掉线",steps=[[20,"",{"state":0}]],outages=outages)
    with pytest.raises(ValueError,match="outages"):validate(d,[case],full=False)
    case["outages"]=[[0,10]]
    validate(d,[case],full=False)
    assert disconnections(case,2)==[True,False]
    with pytest.raises(ValueError):validate(d,[dict(case,offline=True)],full=False)


def test_transfer_formats(tmp_path):
    raw=bytes(range(256))+b"\x17\x20"
    blocks=uf2(raw)
    assert len(blocks)==1024
    for i in range(2):
        h=struct.unpack_from("<8I",blocks,i*512)
        assert h[2:]==(0x200,0x10000000+i*256,256,i,2,0xe48bff56)
        assert blocks[i*512+32:i*512+288]==raw[256*i:256*i+256].ljust(256,b"\xff")
        assert blocks[512*i+508:512*i+512]==b"\x30\x6f\xb1\x0a"
    with pytest.raises(ValueError):uf2(b"")
    check_hex(":020000000102FB\n:00000001FF",b"\1\2",0)
    for line in (":020000000102FB",":020000000102FA\n:00000001FF",":00000001FF"):
        with pytest.raises(ValueError):check_hex(line,b"\1\2",0)
    for blob in (b"",bytes(64),b"\xe9\x01"+bytes(100)):
        with pytest.raises(ValueError):esp_segments(blob)
    bad=tmp_path/"broken.elf"
    bad.write_bytes(bytes(100))
    with pytest.raises(ValueError):load_elf(bad,raw,UNO)
