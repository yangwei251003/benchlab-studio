"""Read the load image and two named symbols directly from a linked AVR, Arm or RISC-V ELF32.
No debug info, external project scripts or tools are executed to prepare a replay.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct
from hashlib import sha256, md5


@dataclass(frozen=True)
class Image:
    entry: int
    bus: int
    fragments: tuple
    used: int
    ram_base: int
    ram_end: int
    flash_base: int
    target: str
    gp: int = 0
    ram_code: tuple = ()


def esp_segments(image):
    """Parse an ESP32-C3 SDK image. Validate checksum, digest and lengths before mapping."""
    def require(ok):
        if not ok:raise ValueError("ESP32-C3 固件头、段长度或校验不合格。")
    require(len(image)>=64 and image[0]==0xe9 and 1<=image[1]<=16 and image[12:14]==b"\x05\0"
            and image[23]==1 and sha256(image[:-32]).digest()==image[-32:])
    pos=24
    checksum=0xef
    segments=[]
    for _ in range(image[1]):
        require(pos+8<len(image)-32)
        start,n=struct.unpack_from("<II",image,pos)
        pos+=8
        require(pos+n<=len(image)-33)
        data=image[pos:pos+n]
        for byte in data:checksum^=byte
        if start:
            require(n>0 and all(start+n<=addr or start>=addr+len(buf) for addr,buf in segments))
            segments.append((start,data))
        else:require(not any(data))
        pos+=n
    require(pos//16*16+48==len(image) and not any(image[pos:-33]) and image[-33]==checksum)
    return sorted(segments)


def esp_manifest(root, offsets):
    """Identify the complete set for the pinned 4 MB profile. Never invoke a flasher."""
    table=(root/"partitions.bin").read_bytes()
    def require(ok):
        if not ok:raise ValueError("分区或引导文件与 DevKitM-1 默认 4 MB 布局不符。")
    require(len(table)==3072)
    partitions=[]
    for pos in range(0,len(table),32):
        if table[pos:pos+2]==b"\xeb\xeb":
            require(md5(table[:pos],usedforsecurity=False).digest()==table[pos+16:pos+32])
            break
        magic,kind,sub,at,size,label=struct.unpack_from("<HBBII16s",table,pos)
        require(magic==0x50aa and at>=0x9000 and at+size<=0x400000 and size>0
                and all(end<=at or begin>=at+size for begin,end,_,_ in partitions))
        partitions.append((at,at+size,kind,sub))
    else:raise ValueError("分区表缺少校验记录。")
    require((0x10000,0x150000,0,16) in partitions and (0xe000,0x10000,1,0) in partitions)
    require(offsets=={"bootloader.bin":0,"partitions.bin":0x8000,"boot_app0.bin":0xe000,"app.bin":0x10000})
    files=[]
    previous=0
    for name,addr in sorted(offsets.items(),key=lambda x:x[1]):
        data=(root/name).read_bytes()
        require(addr>=previous and len(data)>0)
        if name in ("bootloader.bin","app.bin"):esp_segments(data)
        files.append(dict(name=name,offset=hex(addr),size=len(data),sha256=sha256(data).hexdigest()))
        previous=addr+len(data)
    require(previous<=0x150000)
    return dict(board="esp32-c3-devkitm-1",chip="esp32c3",size="4MB",files=files,
                warning="For review only. Back up the device and verify layout first. Do not write app.bin at 0.")


def _esp_load(raw, binary, sections, take, check, b):
    """Compare flash payloads against individual ELF sections (not padded PT_LOADs).
    esptool pads alignment, splits DRAM and embeds the ELF SHA-256 in .flash.appdesc.
    """
    mapped = esp_segments(binary)
    allowed = ((0x3c000000,0x3c400000),(0x42000000,0x42400000),
               (0x40380000,0x403d0000),(0x3fc80000,0x3fcd0000),(0x50000000,0x50002000))
    blocks=[]
    for addr,data in mapped:
        check(any(low<=addr<addr+len(data)<=high for low,high in allowed),"C3 段地址")
        if blocks and blocks[-1][0]+len(blocks[-1][1])==addr:
            old,blob=blocks.pop()
            blocks.append((old,blob+data))
        else:blocks.append((addr,data))
    check(binary[32:36]==b"2T\xcd\xab" and binary[176:208]==sha256(raw).digest(),"C3 应用与 ELF")
    compared=0
    for h in sections:
        if not (h[2]&2 and h[5]) or h[1]==8:continue  # SHF_ALLOC, excluding NOBITS
        addr,size=h[3],h[5]
        expected=take(h[4],size)
        for start,body in blocks:
            if not start<=addr<=start+len(body)-size:continue
            actual=body[addr-start:addr-start+size]
            if addr==blocks[0][0] and size>=176 and actual[:4]==b"2T\xcd\xab":
                actual=actual[:144]+bytes(32)+actual[176:]
            check(actual==expected,"C3 可加载段 "+hex(addr))
            compared+=size
            break
        else:check(False,"C3 缺少程序段 "+hex(addr))
    check(0<len(binary)<=b.flash and compared>0,"C3 分区容量")
    return blocks


def load_elf(file, binary, b):
    """Check load segments against the actual .bin, and model C static initialization."""
    raw = Path(file).read_bytes()
    avr = b.backend == "avr"
    machine, flash, ram, bias = ((83, 0, 0x100 if b.key=="uno" else 0x200, 0x800000)
                                if avr else (40, 0x10000000, 0x20000000, 0))
    esp = b.backend=="pio"
    if esp:machine,flash,ram,bias=243,0x42000000,0x3fc80000,0
    def check(ok, field):
        if not ok:
            raise ValueError("ELF 与目标板、固件或回放接口不符 · "+field+"。请重新构建。")
    def take(pos, size):
        check(0 <= pos <= len(raw) and 0 <= size <= len(raw)-pos, "文件范围")
        return raw[pos:pos+size]
    def unpack(fmt, pos):
        return struct.unpack(fmt, take(pos, struct.calcsize(fmt)))
    header = unpack("<16sHHIIIII6H", 0)
    check(header[0][:7] == b"\x7fELF\x01\x01\x01" and header[1:3] == (2, machine), "指令集")
    ph, sh = header[5:7]
    ps, pn, ss, sn = header[9:13]
    check(ps==32 and ss==40 and 0<pn<80 and 0<sn<512, "段表")
    fragments, memory, matched = [], [], 0
    ram_code=[]
    for i in range(0 if esp else pn):
        kind, pos, addr, src, size, total, flags, _ = unpack("<8I", ph + i*ps)
        if kind != 1 or not total:
            continue
        check(size<=total, "段长度")
        if size:
            start = src-flash
            check(0<=start and start+size<=len(binary) and
                  binary[start:start+size] == take(pos, size), "Flash 镜像")
            matched += size
        if ram <= addr-bias < ram+b.sram:
            dest = addr-bias
            check(dest+total <= ram+b.sram, "RAM")
            if size:
                fragments.append((dest, take(pos, size)))
                if flags&1:ram_code.append((dest,size))
        else:
            check(flash<=addr and addr+total<=flash+b.flash and addr==src, "加载区")
    check((esp or matched) and 0<len(binary)<=b.flash, "Flash 容量")
    sections = [unpack("<10I", sh + i*ss) for i in range(sn)]
    if esp:fragments=_esp_load(raw,binary,sections,take,check,b)
    symbols = {}
    for h in sections:
        if h[2]&2 and ram <= h[3]-bias < ram+b.sram and h[5]:
            memory.append((h[3]-bias, h[5]))
        if h[1] != 2:
            continue
        check(h[9]==16 and h[6]<sn and h[5]<=4*1024*1024, "符号表")
        strings = take(*sections[h[6]][4:6])
        for offset in range(0, h[5], 16):
            n, value, length, _, _, _ = unpack("<3I2BH", h[4]+offset)
            if strings.startswith((b"bench_bus\0", b"bench_tick\0", b"__global_pointer$\0"), n):
                key = strings[n:strings.index(b"\0", n)].decode()
                check(key not in symbols, "入口重复")
                symbols[key] = value, length
    entry, code_bytes = symbols.get("bench_tick", (0,0))
    bus, length = symbols.get("bench_bus", (0,0))
    bus -= bias
    check(length==120 and ram <= bus <= ram+b.sram-length, "总线缓冲区")
    check(code_bytes>0 and flash <= (entry & ~1) < flash+len(binary), "周期入口")
    check(bool(entry&1) == (not avr and not esp), "地址模式")
    gp=symbols.get("__global_pointer$",(0,0))[0]
    if esp:
        check(ram<=gp<ram+b.sram and any(start<=entry<entry+code_bytes<=start+len(blob)
              for start,blob in fragments),"RISC-V 地址")
    used = sum(n for _, n in memory)
    check(0 < used <= b.sram, "静态 RAM")
    return Image(entry, bus, tuple(fragments), used, ram, ram+b.sram, flash, b.key,gp,tuple(ram_code))


def uf2(data):
    """RP2040 flash family, 256-byte pages, no ROM drive discovery or copying."""
    n = (len(data)+255)//256
    if not 0 < n <= 8192:
        raise ValueError("UF2 超出原版 Pico 的 Flash 范围。")
    out = bytearray()
    for i in range(n):
        out.extend(struct.pack("<8I", 0x0a324655, 0x9e5d5157, 0x200, 0x10000000+i*256,
                               256, i, n, 0xe48bff56))
        out.extend(data[i*256:i*256+256].ljust(256, b"\xff"))
        out.extend(bytes(220))
        out.extend(struct.pack("<I", 0x0ab16f30))
    return bytes(out)


def check_hex(text, binary, origin):
    """Verify every emitted load byte, Intel HEX checksums and the EOF."""
    offset = 0
    seen = bytearray(len(binary))
    done = False
    for line in text.splitlines():
        row = bytes.fromhex(line[1:])
        if done or not line.startswith(":") or len(row)<5 or len(row)!=row[0]+5 or sum(row)&255:
            raise ValueError("HEX 记录或校验和错误。")
        kind = row[3]
        payload = row[4:-1]
        if kind == 0:
            pos = offset + int.from_bytes(row[1:3], "big") - origin
            end = pos+len(payload)
            if pos<0 or end>len(binary) or binary[pos:end]!=payload or any(seen[pos:end]):
                raise ValueError("HEX 与已链接固件内容不同。")
            seen[pos:end] = b"\1"*len(payload)
        elif kind in (2, 4) and len(payload)==2:
            offset = int.from_bytes(payload, "big") << (4 if kind==2 else 16)
        elif kind == 1 and not payload:
            done = True
        elif kind not in (3, 5):
            raise ValueError("HEX 记录类型错误。")
    if not done or not any(seen) or any(x and not flag for x,flag in zip(binary,seen)):
        raise ValueError("HEX 与固件长度或结束记录不符。")
