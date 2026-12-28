"""Read an ELF32 little endian Cortex-M firmware and verify its load bytes against .bin.

We start after startup code at the two application entry points. An initialized
.data section and a zeroed .bss are modelled. No USB or vendor SDK code runs.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import struct


@dataclass(frozen=True)
class Image:
    code: tuple
    init: tuple
    begin: int
    tick: int
    port: int
    family: str
    bottom: int
    top: int
    static: int
    matched: int
    flash: int = 0
    text: int = 0


def check(ok, what):
    if not ok:
        raise ValueError("目标 ELF 与交付文件不匹配或尚未支持 · "+what)


def _file(f, limit):
    check(f.resolve()==f.absolute() and f.is_file() and 0<f.stat().st_size<=limit, f.name)
    return f.read_bytes()


def load(out, meta):
    out = Path(out)
    check(meta["elf"]=="firmware.elf" and meta["image"]=="firmware.bin", "镜像类型")
    raw = _file(out/"firmware.elf", 48<<20)
    binary = _file(out/"firmware.bin", 16<<20)
    check(sha256(binary).hexdigest()==meta["image_sha256"], "镜像摘要")
    if "elf_sha256" in meta:
        check(sha256(raw).hexdigest()==meta["elf_sha256"], "ELF 摘要")
    if meta.get("fqbn", "").startswith("arduino:avr:"):
        from .forge_avr import parse as parse_avr
        return parse_avr(raw, binary, meta)
    return parse(raw,binary,meta)


def parse(raw, binary, meta):
    def read(pos, size):
        check(0<=pos<=len(raw) and 0<=size<=len(raw)-pos, "表越界")
        return raw[pos:pos+size]

    def unpack(fmt, off):
        return struct.unpack(fmt,read(off,struct.calcsize(fmt)))

    header = unpack("<16sHHIIIII6H",0)
    check(header[0][:7]==b"\x7fELF\x01\x01\x01" and header[1:3]==(2,40), "要求 ARM ELF32")
    ph, sh = header[5:7]
    ps, pn, ss, sn = header[9:13]
    check(ps==32 and ss==40 and 0<pn<128 and 0<sn<=1024, "段表")
    memory, flash = meta["ram"], meta["flash"]
    check(type(memory)==type(flash)==int and 1024<=memory<=8<<20 and 0<len(binary)<=flash<=16<<20,
          "板卡 Flash / RAM 容量")
    segments = []
    for i in range(pn):
        kind,pos,va,pa,sz,total,flags,_=unpack("<8I", ph+i*32)
        if kind==1 and total:
            check(sz<=total and pos+sz<=len(raw), "加载区")
            segments.append((pos,va,pa,sz,total))
    sections = [unpack("<10I", sh+i*40) for i in range(sn)]
    check(header[13]<sn, "节名表")
    names=read(*sections[header[13]][4:6])
    chosen=meta.get("image_sections",[])
    check(isinstance(chosen,list) and (not chosen or ".text" in chosen), "打包规则")
    stack = (b"__StackTop",b"_estack",b"_estack0",b"__stack",b"_stack",b"__stack_top")
    entry = (b"bl_start",b"bl_tick",b"bl_port")
    symbols = {}
    copies, rom, ram, allocations = [], [], [], []
    for h in sections:
        _,kind,flags,va,pos,size,link,_,_,stride=h
        if not size:
            continue
        if kind==2:
            check(link<sn and stride==16 and size%16==0 and size<=4<<20, "符号表")
            table=read(*sections[link][4:6])
            for off in range(pos,pos+size,16):
                n,v,length,info,_,idx=unpack("<3I2BH",off)
                if not idx or n>=len(table):
                    continue
                name=table[n:n+32].split(b"\0",1)[0]
                if name in entry:
                    check(name not in symbols and v&1 and length and info&15==2 and idx<sn,
                          "Thumb 入口 "+name.decode())
                    symbols[name]=v
                elif name in stack:
                    symbols[name]=v
        if not flags&2:
            continue
        check(va+size<=0x100000000 and size<=16<<20 and
              not any(p<va+size and va<p+n for p,n in allocations), "地址重叠")
        allocations.append((va,size))
        title=names[h[0]:h[0]+100].split(b"\0",1)[0].decode("ascii",errors="replace")
        if kind==8 and title in (".stack_dummy",".stack",".vector_table"):
            # Board linker reservations. Initial MSP is taken from the ELF.
            continue
        if kind!=8 and chosen and title not in chosen:
            check(not flags&5 and title in (".id_code",".ARM.exidx",".ARM.extab"),"不允许滤除装载区 "+title)
            continue
        is_ram = 0x10000000<=va<0x40000000 and (flags&1 or kind==8 or va>=0x20000000)
        if is_ram:
            ram.append((va,size,b""))
        if kind==8:
            check(is_ram,"未初始化区")
            continue
        # The first PT_LOAD can include page-aligned ELF headers. Only
        # SHF_ALLOC sections, transported at their LMA, go into a raw binary.
        choices = [pa+va-base for offset,base,pa,n,total in segments
                   if base<=va and va+size<=base+n and pos-offset==va-base]
        check(len(choices)==1, f"未找到唯一加载映射 {va:#x}")
        body=read(pos,size)
        copies.append((choices[0],body))
        if is_ram:
            ram[-1]=(va,size,body)
        else:
            check(choices[0]==va and va<0x20000000, "非片内代码")
            rom.append((va,body))
    check(rom and ram and all(n in symbols for n in entry),"缺少应用或端口入口")
    origin=min(p for p,_ in copies)
    cursor=0
    for p,b in sorted(copies):
        i=p-origin
        check(i>=cursor and i+len(b)<=len(binary) and not any(binary[cursor:i]) and binary[i:i+len(b)]==b,
              "可加载段字节")
        cursor=i+len(b)
    check(cursor==len(binary), "多余载荷")
    pointers=tuple(symbols[s] for s in entry)
    check(len(set(pointers))==3 and all(any(p<=v-1<p+len(b) for p,b in rom) for v in pointers),
          "入口地址")
    bottom=min(p for p,_,_ in ram)
    top=next((symbols[s] for s in stack if s in symbols and bottom<symbols[s]<=bottom+memory), None)
    if not top:
        # Most Arm vector tables start with the initial value of MSP.
        msp=int.from_bytes(binary[:4],"little")
        check(bottom<msp<=bottom+memory,"找不到初始栈顶")
        top=msp
    check(top%8==0 and all(bottom<=p<=p+n<=top for p,n,_ in ram), "RAM 范围")
    static=max(p+n for p,n,_ in ram)-bottom
    check(top-bottom-static>=512,"可用栈不足 512 字节")
    # Select the CPU from the effective compiler flags, never from the board name.
    cpu=meta.get("mcu","").lower().removeprefix("cortex-")
    family="m0" if cpu in ("m0plus","m0+") else cpu
    check(family in ("m0","m3","m4","m7","m33"), "处理器型号 "+cpu)
    return Image(tuple(rom),tuple((a,b) for a,_,b in ram if b),*pointers,family,bottom,top,static,
                 sum(len(b) for _,b in copies))
