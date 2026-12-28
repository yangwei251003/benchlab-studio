"""Synthetic ELF/ABI regressions. CPU test runs only with the pinned runtime."""
from hashlib import sha256
import os
import struct

import pytest

from lab import forge_avr as avr, forge_sdk, forge_elf, forge_firmware as fw


def elf_fixture():
    raw=bytearray(1536)
    def item(fmt,i,*v):
        struct.pack_into(fmt,raw,i,*v)
    item("<16sHHIIIII6H",0,b"\x7fELF\x01\x01\x01",2,83,1,0,52,192,0x85,52,32,3,40,4,0)
    text=b"\x00\x00"+b"\x08\x95"*3
    for i,row in enumerate([(512,0,0,8,8,5),(520,0x800100,8,2,2,6),(522,0x800102,10,0,4,6)]):
        item("<8I",52+i*32,1,*row,1)
    raw[512:522]=binary=text+b"\xaa\xbb"
    names=b"\0bl_start\0bl_tick\0bl_port\0__stack\0"
    item("<10I",232,0,1,6,0,512,8,0,0,2,0)
    item("<10I",272,0,2,0,0,600,80,3,1,4,16)
    item("<10I",312,0,3,0,0,800,len(names),0,0,1,0)
    raw[800:800+len(names)]=names
    for i,name in enumerate((b"bl_start",b"bl_tick",b"bl_port",b"__stack"),1):
        item("<3I2BH",600+i*16,names.index(name),i*2 if i<4 else 0x8ff,2,18,0,1 if i<4 else 0xfff1)
    meta=dict(fqbn="arduino:avr:sample",mcu="atmega328p",flash=32256,ram=2048,
              physical_ram=2048,ram_start=256,physical_flash=32768,
              elf="firmware.elf",image="firmware.bin",image_sha256=sha256(binary).hexdigest())
    return raw,binary,meta


def test_avr_known_entry_points_and_initial_data(tmp_path):
    raw,bin,meta=elf_fixture()
    (tmp_path/"firmware.elf").write_bytes(raw)
    (tmp_path/"firmware.bin").write_bytes(bin)
    target=forge_elf.load(tmp_path,meta)
    assert target.family=="avr" and target.top==2304 and target.static==6
    assert (target.begin,target.tick,target.port)==(2,4,6)
    assert target.init==((0x100,b"\xaa\xbb"),)
    assert target.flash==32768 and target.matched==10


@pytest.mark.parametrize("offset,value",[(0,0),(18,40),(36,3),(52+12,1),(52+32+8,1),
                                        (52+64+9,0),(512,54),(616+4,3),(632+4,2),
                                        (648+4,8),(664+4,0),(616+12,0),(272+36,1)])
def test_reject_tampered_avr(offset,value):
    raw,bin,meta=elf_fixture()
    raw[offset]=value
    with pytest.raises(ValueError):
        avr.parse(raw,bin,meta)


@pytest.mark.parametrize("change",[{"ram":1023},{"physical_ram":1024},{"physical_flash":26000},
                                     {"ram_start":1},{"mcu":"cortex-m4"},{"flash":8}])
def test_reject_wrong_limits(change):
    raw,bin,meta=elf_fixture()
    with pytest.raises(ValueError):
        avr.parse(raw,bin,{**meta,**change})


def test_avr_only_thin_bridge_changes():
    spec=dict(period=50,features=["i2c","sd","usb"])
    app="void appBegin(uint32_t now){} void appTick(uint32_t now){}"
    common=fw.make_sketch(spec,[],app)
    small=fw.make_sketch(dict(spec,fqbn="arduino:avr:any"),[],app)
    assert all(common[k]==small[k] for k in common if k!="bench.cpp")
    assert '==26,"AVR port ABI"' in small["bench.cpp"]
    assert 'static int32_t io(' in small["bench.cpp"]


@pytest.mark.parametrize("size",[2,16,65534,65536,65538,141614,253952])
def test_output_hex_roundtrip(size):
    data=bytes(range(256))*(size//256)+bytes(range(size%256))
    assert forge_sdk._avr_hex(avr.ihex(data),253952)==data


def test_runtime_fails_closed(tmp_path,monkeypatch):
    monkeypatch.setattr(avr,"tools_home",lambda:tmp_path)
    with pytest.raises(ValueError,match="缺少"):
        avr.runtime()
    (tmp_path/"node").mkdir()
    (tmp_path/"node/node.exe").write_bytes(b"not executable")
    with pytest.raises(ValueError,match="摘要变化"):
        avr.runtime()


@pytest.mark.skipif(os.getenv("BENCHLAB_FORGE_AVR")!="1",reason="opt-in verified Node and AVR8js")
def test_real_avr_instructions_and_loop_limit():
    raw,bin,meta=elf_fixture()
    image=avr.parse(raw,bin,meta)
    for payload in (bin,bin[:4]+b"\xff\xcf"+bin[6:]):
        from dataclasses import replace
        cpu=avr.AvrMachine(replace(image,code=((0,payload),)),None)
        try:
            cpu.invoke(image.begin,0,0xfffffffe)
            if payload==bin:
                cpu.invoke(image.tick,4,0xfffffffe)
            else:
                with pytest.raises(ValueError,match="循环超限"):
                    cpu.invoke(image.tick,2,0xfffffffe)
        finally:
            cpu.close()
