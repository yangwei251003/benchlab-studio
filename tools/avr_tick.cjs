/* Run the exact AVR function linked into the user's HEX. No project JS is loaded.
   stdin is a validated memory image and raw GPIO words. stdout is the binary bus log. */
"use strict";
const fs = require("node:fs");
const { CPU, avrInstruction } = require(process.argv[2]);
function execute(x) {
    const flash = new Uint16Array(x.mega ? 131072 : 16384);
    new Uint8Array(flash.buffer).set(Buffer.from(x.flash, "base64"));
    const cpu = new CPU(flash, x.end - 256);
    const last = flash.length - 1;
    const sp = x.end - 1;
    const size = x.mega ? 3 : 2;
    const data = cpu.data;
    for (const [addr, bytes] of x.initial) data.set(Buffer.from(bytes, "base64"), addr);
    const frames = Buffer.alloc(x.levels.length * 120);
    let ack = 0;
    for (let i=0; i<x.levels.length; ++i) {
        cpu.pc = x.entry / 2;
        cpu.SP = sp - size;
        data[sp] = last;
        data[sp-1] = last >> 8;
        if (x.mega) data[sp-2] = last >> 16;
        // AVR-GCC passes the first uint32_t argument in r22:r25, LSB first.
        const now = x.clock ? x.clock[i] : 10*i;
        for (let j=0; j<4; ++j) data[22+j] = now >>> (j*8);
        data[x.bus] = x.levels[i];
        data[x.bus+1] = x.levels[i] >> 8;
        data[x.bus+2] = ack;
        if (x.codes) {
            data[x.bus+116] = x.codes[i];
            data[x.bus+117] = x.codes[i] >> 8;
        }
        const start = cpu.cycles;
        // Bound hung control loops independently of the process wall-time limit.
        while (cpu.pc !== last) {
            avrInstruction(cpu);
            if (cpu.cycles - start > 160000 || cpu.pc*2 >= x.length && cpu.pc !== last)
                throw new Error("tick " + i + " exceeded the AVR instruction budget or left the image");
        }
        if (cpu.SP !== sp || data[1] !== 0) throw new Error("invalid stack or zero register at tick " + i);
        if (data[x.bus+82]) ack = x.offline[i] ? 0 : 1;
        frames.set(data.subarray(x.bus,x.bus+120),i*120);
    }
    process.stdout.write(frames);
}
try {
    execute(JSON.parse(fs.readFileSync(0, "utf8")));
} catch (err) {
    process.stderr.write(err.message);
    process.exitCode = 1;
}
