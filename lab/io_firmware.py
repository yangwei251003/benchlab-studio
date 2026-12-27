"""Generate one interface used by the application, register driver and tests."""
from __future__ import annotations

from .targets import profile


def port(pin):
    return (16 if pin[1]=="B" else 0)+int(pin[2:])


def header(d):
    b=profile(d)
    rows=['#pragma once','#include <stdint.h>',
          '/* Only implement control() in firmware/logic.c. Include "io.h".',
          ' * 10 ms per call, now starts at 0. Every output starts at zero / spaces.',
          ' * in is a FULL active-bit mask, polarity corrected, N consecutive samples.',
          ' * On boot all bits read inactive until qualified. No delays or I/O here.',
          ' * io_line replaces a row, io_char writes one cell, io_num writes decimal',
          ' * from col (left aligned, no padding). Zero-based rows 0..3, columns 0..15.',
          ' * ASCII A-Z 0-9 and space : . - / + = ! ? [ ] _ % * < > are supported.',
          ' * servo_us 0 suppresses pulses, 1000..2000 commands position, never assume',
          ' * feedback from a command. leds is a mask ORed from LED_ constants. */',
          'typedef struct { uint16_t servo_us; uint8_t state, leds; uint16_t value; char text[4][17]; } Output;',
          'void control(uint32_t now, uint32_t in, Output *out);',
          'void io_line(Output *out, unsigned row, const char *s);',
          'void io_char(Output *out, unsigned row, unsigned col, char value);',
          'void io_num(Output *out, unsigned row, unsigned col, unsigned value);',
          'unsigned io_online(void); /* last OLED transfer acknowledged, initially 0 */',
          f'#define IO_HAS_SERVO {int(bool(d["servo"]))}',
          f'#define IO_HAS_OLED {int(d["oled"])}',
          f'#define IO_NINPUT {len(d["inputs"])}',
          f'#define IO_NLED {len(d["leds"])}',
          f'#define IO_SETTLE_MS {max((i["ms"] for i in d["inputs"]),default=10)}u']
    if d.get("raw_inputs"):
        rows+=['#define IO_HAS_RAW 1',
               'uint32_t io_raw(void); /* unfiltered active-bit mask from this tick; same polarity as in */']
    if d.get("pot"):
        rows.extend(["#define IO_HAS_POT 1",f"#define IO_POT {b.number(b.knob)} /* {b.knob} */",
                     f"#define IO_ADC_MAX {b.adc_max}u",
                     "uint16_t io_adc(void); /* current 10 ms sample, unsigned 0..IO_ADC_MAX */"])
    if d.get("hx711"):
        rows+=['#define IO_HAS_HX711 1',
               'int32_t io_adc(void); /* last signed 24-bit code, 0 before first sample */',
               'unsigned io_fresh(void); /* 1 only on a tick with a new conversion */']
        scale=d["hx711"].get("scale")
        if scale:
            from .io_plan import bridge_counts
            rows+=[f'#define IO_REF_MIN {scale["min"]} /* allowed reference delta, inclusive */',
                   f'#define IO_REF_MAX {scale["max"]}',
                   f'#define IO_REF_NOMINAL {bridge_counts(scale)} /* theoretical, not measured */']
    for i,p in enumerate(d["inputs"]):
        rows.append(f'#define IN_{p["id"]} (1u << {i}) /* {p["pin"]} {p["kind"]}, {p["active"]}, {p["ms"]} ms */')
    for i,p in enumerate(d["leds"]):
        rows.append(f'#define LED_{p["id"]} (1u << {i}) /* {p["pin"]} */')
    if not b.legacy:
        rows.extend([f'/* {b.name}, {b.chip}, {b.tool}, {b.volts}. */',
                     '#define IO_FAMILY '+{"uno":"328","mega":"2560","pico":"2040","c3":"32"}[b.key],
                     f'#define IO_SCL {b.number(b.scl)} /* {b.scl} */',
                     f'#define IO_SDA {b.number(b.sda)} /* {b.sda} */',
                     '#define IO_ADDRESS 0x3c',
                     f'#define IO_PWM {b.number(b.pwm)} /* {b.pwm} */'])
        for name,items in (('SENSE',d["inputs"]),('LIGHT',d["leds"])):
            rows.append('#define IO_'+name+'_PINS { '+', '.join(str(b.number(p["pin"])) for p in items)+' }')
        if b.backend=="avr":
            rows.append('/* AVR int and io_num arguments are 16-bit; use 32-bit UL math for timers. */')
    rows.append('#define IO_CHANNELS { '+', '.join(
        '{%d,%d,%d}'%(b.number(p["pin"]),int(p["active"]=="low"),p["ms"]//10) for p in d["inputs"])+' }')
    return '\n'.join(rows)+'\n'

# The base driver stays byte-for-byte identical for projects without this option.
BRIDGE = """
/* Single supply logic, A/128. HSI 8 MHz. No application IRQs or waits on DOUT.
 * Check tHIGH / tLOW on the actual board before using the readings. */
#define HX_DATA (1u<<10)
#define HX_CLK  (1u<<11)
volatile int32_t io_bridge[2]; /* observable readback: last signed code, fresh flag */
int32_t io_adc(void) { return io_bridge[0]; }
unsigned io_fresh(void) { return (unsigned)io_bridge[1]; }
static inline void hx_hold(void) {
    __asm volatile("nop; nop; nop; nop" ::: "memory");
}
static void hx_sample(void) {
    io_bridge[1]=0;
    if (REG(GPIOB+8)&HX_DATA) return;
    hx_hold();
    uint32_t bits=0;
    for (unsigned i=0; i<25; ++i) {
        REG(GPIOB+16)=HX_CLK;
        hx_hold();
        if (i<24) bits=(bits<<1) | ((REG(GPIOB+8)&HX_DATA)!=0);
        REG(GPIOB+16)=HX_CLK<<16;
        hx_hold();
    }
    /* A stalled low line is not a repeated stream of zeroes. */
    if (!(REG(GPIOB+8)&HX_DATA)) return;
    io_bridge[0]=(int32_t)(bits^0x800000u)-0x800000;
    io_bridge[1]=1;
}
"""


def driver(d,source):
    if not profile(d).legacy:
        from .config import BASE
        # Preserve the F103 user's driver and its exact glyphs/formatting helpers.
        text=source[source.index("void io_char("):source.index("unsigned io_online(")]
        font=source[source.index("static uint8_t column("):source.index("static int present(")]
        template=(BASE/"firmware/ports/sampled.c").read_text(encoding="utf8")
        return template.replace("/* @text */",text.strip()).replace("/* @font */",font.strip())
    if d.get("oled") and d.get("version",1)>=2:
        # v1 installations and their archived receipts keep their original driver.
        tag="    unsigned page=cursor/8u, x=(cursor%8u)*16u;"
        old="column(io_surface[page/2]"
        if source.count(tag)!=1 or source.count(old)!=1:
            raise ValueError("显示驱动版本不匹配。请从完整安装包重新生成。")
        source=source.replace(tag,
            "    static char scan[4][16];\n"
            "    if (!cursor) for (unsigned r=0; r<4; ++r)\n"
            "        for (unsigned c=0; c<16; ++c) scan[r][c]=io_surface[r][c];\n"
            +tag).replace(old,"column(scan[page/2]")
    if d.get("raw_inputs"):
        # Reuse the exact GPIO snapshot. A second read could see a different contact edge.
        for tag,value in (
            ("static uint32_t sample(void) {",
             "static volatile uint32_t io_snapshot;\n"
             "uint32_t io_raw(void) { return io_snapshot; }\n"
             "static uint32_t sample(void) {\n    uint32_t mask=0;"),
            ("        if (active == ((qualified", "        mask |= active << i;\n        if (active == ((qualified"),
            ("    return qualified;", "    io_snapshot=mask;\n    return qualified;")):
            if source.count(tag)!=1:raise ValueError("输入采样驱动版本不匹配。请从完整安装包重新生成。")
            source=source.replace(tag,value)
    if not d.get("hx711"):return source
    for tag,value in (
        ("int main(void) {",BRIDGE+"\nint main(void) {"),
        ("    REG(T3+0x28)=7;","    REG(GPIOB+16)=HX_DATA|(HX_CLK<<16);\n"
            "    mode(26,8); mode(27,2); /* PB10 input pull-up, PB11 output */\n    REG(T3+0x28)=7;"),
        ("        uint32_t active=sample();","        hx_sample();\n        uint32_t active=sample();")):
        if source.count(tag)!=1:raise ValueError("I/O 驱动版本不匹配。请从完整安装包重新生成。")
        source=source.replace(tag,value)
    return source
