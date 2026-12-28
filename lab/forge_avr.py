"""Classic Arduino AVR execution adapter. Images and I/O only, no model code in JS."""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
import os
import struct
import subprocess

from .config import BASE, tools_home
from .assistant import FLAGS
from .forge_elf import Image, check


def parse(raw, binary, meta):
    def take(pos, n):
        check(0 <= pos <= len(raw) and 0 <= n <= len(raw)-pos, "AVR 表越界")
        return raw[pos:pos+n]

    def unpack(fmt, pos):
        return struct.unpack(fmt, take(pos, struct.calcsize(fmt)))

    hdr = unpack("<16sHHIIIII6H", 0)
    check(hdr[0][:7] == b"\x7fELF\x01\x01\x01" and hdr[1:3] == (2, 83), "要求 AVR ELF32")
    ph, sh = hdr[5:7]
    ps, pn, ss, sn = hdr[9:13]
    check(ps == 32 and ss == 40 and 0 < pn < 32 and 0 < sn <= 256, "AVR 段表")
    ram, limit = meta["ram"], meta["flash"]
    check(type(ram) == type(limit) == int and 1024 <= ram <= 16384
          and 0 < len(binary) <= limit <= 262144 and not len(binary)%2, "AVR 存储容量")
    # Use the compiler MCU and absolute linker symbols, never parse the sales name.
    flash = meta.get("physical_flash")
    bottom = meta.get("ram_start")
    check(type(flash) == type(bottom) == int and limit <= flash <= 262144 and not flash&(flash-1)
          and 256 <= bottom <= 4096 and meta.get("physical_ram") == ram,
          "AVR 芯片头文件与板卡存储定义不符")
    top = bottom+ram
    check(meta["mcu"].lower().startswith("atmega") and hdr[7]&127 in (4, 5, 6, 51),
          "仅支持经典 ATmega 处理器")
    text, load, data = b"", [], []
    for i in range(pn):
        kind, off, v, p, n, total, flags, _ = unpack("<8I", ph+i*32)
        if kind != 1 or not total:
            continue
        check(n <= total and total <= flash, "AVR 加载区")
        body = take(off, n)
        if v == 0:
            check(p == 0 and flags&1 and not text and n == total and not n%2, "AVR 程序区")
            text = body
        else:
            a = v-0x800000
            check(bottom <= a < a+total <= top and not flags&1, "AVR 数据区")
            data.append((a, total, body))
        if n:
            load.append((p, body))
    cursor = 0
    for pos, block in sorted(load):
        check(pos == cursor and binary[pos:pos+len(block)] == block, "AVR 可加载段字节")
        cursor += len(block)
    check(text and data and cursor == len(binary), "AVR 镜像长度")
    cursor = bottom
    check(all(not b or (a == bottom and b == binary[len(text):]) for a, _, b in data),
          "AVR 初始化映射")
    for addr, n, _ in sorted(data):
        check(cursor <= addr, "AVR 数据地址重叠")
        cursor = addr+n
    check(top-cursor >= 192, "AVR 剩余 SRAM 不足 192 字节")
    sections = [unpack("<10I", sh+i*40) for i in range(sn)]
    entry = (b"bl_start", b"bl_tick", b"bl_port")
    symbols = {}
    for _, kind, _, _, pos, size, link, _, _, stride in sections:
        if kind != 2:
            continue
        check(link < sn and stride == 16 and size%16 == 0 and size <= 4<<20, "AVR 符号表")
        names = take(*sections[link][4:6])
        for i in range(pos, pos+size, 16):
            offset, value, length, info, _, idx = unpack("<3I2BH", i)
            if not idx or offset >= len(names):
                continue
            key = bytes(names[offset:offset+32]).split(b"\0", 1)[0]
            if key in entry:
                check(key not in symbols and 0 < value < value+length <= len(text)
                      and not value%2 and info&15 == 2 and idx < sn and sections[idx][2]&4,
                      "AVR 入口 "+key.decode())
                symbols[key] = value
            elif key == b"__stack":
                symbols[key] = value
    check(symbols.get(b"__stack") == top-1, "板卡与 AVR 栈顶不符")
    check(len(set(symbols.get(k, 0) for k in entry)-{0}) == 3, "AVR 缺少应用入口或总线端口")
    return Image(((0, binary),), tuple((a, b) for a, _, b in data if b),
                 *(symbols[k] for k in entry), "avr", bottom, top, cursor-bottom,
                 len(binary), flash, len(text))


def ihex(binary):
    """Intel HEX, extended linear address records for large program memories."""
    if not binary or len(binary) > 262144:
        raise ValueError("AVR HEX 程序区长度无效。")

    def record(pos, kind, data):
        block = struct.pack(">BHB", len(data), pos, kind)+data
        return b":"+block.hex().upper().encode()+b"%02X\n" % (-sum(block)&255)

    chunks = []
    for i in range(0, len(binary), 16):
        if i and not i%65536:
            chunks.append(record(0, 4, (i >> 16).to_bytes(2, "big")))
        chunks.append(record(i & 65535, 0, binary[i:i+16]))
    return b"".join(chunks+[record(0, 1, b"")])


# Digests of files from the pinned Node and AVR8js archives in setup_boards.
_HASH = {
    "node/node.exe": "3331e1ffe19874215472217c5e94f5a0c6d8e18c4ac7111d3937aa0ad5e9b4a5",
    "cpu.js": "f2103091c3911989b568c0287424c1f18a71bb65a50bd784cb910b5997f00251",
    "instruction.js": "a80cb750d6bab9b7ba64410280f9d87c2a9d70cb069a258091d74967b63a22b2",
    "interrupt.js": "044fb4f21b1f2658c65852d2bf90b101b86aaefc6d2703fd80581e80b5096cde",
}


@lru_cache(maxsize=10)
def _digest(path, size, mtime, inode):
    with path.open("rb") as f:
        from hashlib import file_digest
        return file_digest(f, sha256).hexdigest()


def runtime():
    root = tools_home()
    package = root/"node_modules/avr8js/dist/cjs/cpu"
    for key, expected in _HASH.items():
        path = (package if key.endswith(".js") else root)/key
        if not path.is_file() or path.resolve() != path.absolute():
            raise ValueError("缺少可信的 AVR 回放工具。请联网安装固定版本的 Node 和 AVR8js。")
        stat = path.stat()
        if stat.st_size > 150<<20 or _digest(path, stat.st_size, stat.st_mtime_ns, stat.st_ino) != expected:
            raise ValueError("AVR 回放工具摘要变化，已阻止执行。请将原工具目录改名后重新安装。")
    if (package/"interrupt").exists():
        raise ValueError("AVR8js 安装目录出现意外文件，请重新安装。")
    return root/"node/node.exe", package


def ensure(notify=print):
    from tools import setup_boards as pkg
    notify("核验 AVR 指令回放工具 · Node + AVR8js")
    with pkg.install_lock():
        for name in ("node", "node_modules/avr8js"):
            pkg.install_zip(name)
    runtime()


class AvrMachine:
    def __init__(self, image, model):
        node, package = runtime()
        self.model = model
        self.image = image
        env = {key: value for key, value in os.environ.items()
               if key.upper() in {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "NUMBER_OF_PROCESSORS"}}
        self.p = subprocess.Popen(
            [str(node), str(BASE/"tools/forge_avr.cjs"), str(package)],
            cwd=BASE, creationflags=FLAGS, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            binary = image.code[0][1]
            self._write(struct.pack("<7I", image.flash, image.text, image.bottom, image.top, image.static,
                                    image.port, len(binary))+binary)
        except BaseException:
            self.close()
            raise

    def _read(self, n):
        data = self.p.stdout.read(n)
        if len(data) != n:
            raise ValueError("AVR 指令回放进程提前退出，检查 Node 和 AVR8js 版本。")
        return data

    def _write(self, data):
        self.p.stdin.write(data)
        self.p.stdin.flush()

    def close(self):
        if self.p.poll() is None:
            self.p.terminate()
        self.p.communicate(timeout=5)

    def invoke(self, target, elapsed, since):
        self._write(struct.pack("<2I", target, (elapsed+since)&0xffffffff))
        while True:
            flag = self._read(1)
            if flag == b"D":
                return
            if flag == b"E":
                raise ValueError("AVR · "+self._read(self._read(1)[0]).decode("utf8", "replace"))
            if flag != b"T":
                raise ValueError("AVR 总线帧损坏")
            op, a, b, size, n, pathlen = struct.unpack("<5IB", self._read(21))
            if max(size, n) > 2048 or pathlen > 12:
                raise ValueError("AVR 总线长度超限")
            rc, answer = self.model.exchange(op, a, b, self._read(size), n, elapsed, self._read(pathlen))
            self._write(struct.pack("<iI", rc, len(answer))+answer)
