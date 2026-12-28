'use strict';
// A fixed binary protocol. Input can only supply bytes for the simulated AVR,
// register values and port replies. There is no JS or package name in a test.
const fs = require("node:fs");
const path = require("node:path");
const { CPU } = require(path.join(process.argv[2], "cpu.js"));
const { avrInstruction } = require(path.join(process.argv[2], "instruction.js"));
function input(count) {
    const data = Buffer.alloc(count);
    for (let i = 0; i < count;) {
        const got = fs.readSync(0, data, i, count - i);
        if (!got) process.exit(0);
        i += got;
    }
    return data;
}
function send(buf) {
    for (let i = 0; i < buf.length;) i += fs.writeSync(1, buf, i, buf.length - i);
}
function expect(ok, message) {
    if (!ok) throw Error(message);
}
function replay() {
    const cfg = input(28);
    const flash = cfg.readUInt32LE(0), text = cfg.readUInt32LE(4);
    const bottom = cfg.readUInt32LE(8), top = cfg.readUInt32LE(12);
    const used = cfg.readUInt32LE(16), gate = cfg.readUInt32LE(20) / 2;
    const length = cfg.readUInt32LE(24);
    expect(flash <= 262144 && length <= flash && text <= length && top <= 65536 &&
           bottom >= 256 && length - text <= used && bottom + used < top, "存储范围无效");
    const rom = new Uint16Array(flash / 2);
    const code = input(length);
    new Uint8Array(rom.buffer).set(code);
    const cpu = new CPU(rom, top - 256);
    const ram = Buffer.from(cpu.data.buffer);
    ram.set(code.subarray(text), bottom);
    const width = cpu.pc22Bits ? 3 : 2, end = rom.length - 1;
    function u32(addr) { return ram.readUInt32LE(addr); }
    function u16(addr) { return ram.readUInt16LE(addr); }
    function valid(addr, n) {
        expect(Number.isInteger(addr) && addr >= bottom && addr + n <= top, "SRAM 访问越界");
        return addr;
    }
    function transact() {
        // AVR-GCC pointer in r25:r24. Packed by the ATmega ABI (byte alignment).
        const r = valid(u16(24), 26);
        const op = u32(r), tx = u16(r+12), sz = u32(r+14);
        const rx = u16(r+18), n = u32(r+20), file = u16(r+24);
        expect(op >= 1 && op <= 16 && Math.max(sz, n) <= 2048, "总线端口或传输长度异常");
        if (n) valid(rx, n);
        if (sz) valid(tx, sz);
        let len = 0;
        if (file) while (ram[valid(file+len, 1)]) expect(++len <= 12, "文件名过长");
        const out = Buffer.alloc(22 + sz + len);
        out[0] = 84;
        ram.copy(out, 1, r, r+12);
        out.writeUInt32LE(sz, 13);
        out.writeUInt32LE(n, 17);
        out[21] = len;
        if (sz) ram.copy(out, 22, tx, tx+sz);
        if (len) ram.copy(out, 22+sz, file, file+len);
        send(out);
        const reply = input(8), got = reply.readUInt32LE(4);
        expect(got <= n, "回包过长");
        if (got) ram.set(input(got), rx);
        ram.writeInt32LE(reply.readInt32LE(0), 22);
        const sp = cpu.SP + width;
        valid(sp, 1);
        cpu.SP = sp;
        cpu.pc = ram[sp] | (ram[sp-1] << 8) | (width === 3 ? ram[sp-2] << 16 : 0);
    }
    for (;;) {
        const request = input(8), sp = top-1;
        cpu.pc = request.readUInt32LE(0) / 2;
        cpu.SP = sp-width;
        ram[sp] = end & 255;
        ram[sp-1] = (end >> 8) & 255;
        if (width === 3) ram[sp-2] = end >> 16;
        ram[1] = 0;
        ram.writeUInt32LE(request.readUInt32LE(4), 22);
        for (let count = 0; cpu.pc !== end; count++) {
            expect(count < 1200000 && cpu.pc >= 0 && cpu.pc < text / 2, "循环超限或程序计数器越界");
            expect(cpu.SP >= bottom + used - 1 && cpu.SP < top, "栈与静态数据重叠或栈越界");
            if (cpu.pc === gate) transact();
            else avrInstruction(cpu);
        }
        expect(cpu.SP === sp && ram[1] === 0, "函数返回栈或零寄存器异常");
        send(Buffer.from("D"));
    }
}
try { replay(); }
catch (e) {
    const error = Buffer.from(String(e.message)).subarray(0, 240);
    send(Buffer.concat([Buffer.from([69, error.length]), error]));
    process.exitCode = 1;
}
