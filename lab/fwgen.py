"""Generate portable C source for the built-in F103 board profile."""
from .spec import validate

TRIGGERS = {"after":0,"pressed":1,"released":2,"above":3,"below":4}
INPUTS = {"none":0,"button":1,"light":2,"pot":2}


def port(pin):
    return "GPIO"+pin[1]+", "+pin[2:]+"u"


def header(spec):
    data=validate(spec)
    inp=data["input"]
    lines=[
        "/* Generated from circuit.json. Change wiring in BenchLab and regenerate. */",
        "#pragma once",
        "#define GPIOA 0x40010800u",
        "#define GPIOB 0x40010c00u",
        "#define SAMPLE_MS 10u",
        "#define INPUT_MODE %du"%INPUTS[inp["kind"]],
        "#define CHANNELS %du"%len(data["outputs"])]
    if inp["pin"]:
        lines += ["#define INPUT_PIN "+port(inp["pin"]), "#define INPUT_CH "+inp["pin"][2:]+"u"]
    for i,out in enumerate(data["outputs"]):
        lines.append(f"#define LED{i+1} "+port(out["pin"]))
    lines.extend(["typedef struct { uint32_t bank, pin; } Pin;",
                  "static const Pin leds[CHANNELS] = {"])
    for i in range(len(data["outputs"])):
        lines.append("    { LED%d },"% (i+1))
    lines.extend(["};","typedef struct { uint32_t mask, event, value, next; } Step;",
                  "static const Step steps[] = {"])
    for s in data["states"]:
        mask=sum(1<<i for i in s["on"])
        lines.append("    { %du, %du, %du, %du },"%(mask,TRIGGERS[s["when"]],s["value"],s["goto"]))
    return "\n".join(lines+["};",""])


MAIN = r'''/* STM32F103C8/CB. HSI=8 MHz after reset. SWD remains enabled. */
#include "bench.h"
#include "pins.h"

#define ADC1 0x40012400u
#define SYSTICK 0xe000e010u
#define BIT(n) (1u << (n))

static void config(uint32_t bank, uint32_t pin, uint32_t mode) {
    uint32_t reg = bank + 4u * (pin / 8u);
    uint32_t shift = 4u * (pin % 8u);
    REG(reg) = (REG(reg) & ~(15u << shift)) | (mode << shift);
}
static void drive(uint32_t mask) {
    for (unsigned i = 0; i < CHANNELS; ++i) {
        Pin led = leds[i];
        REG(led.bank + 16u) = BIT(led.pin + ((mask & BIT(i)) ? 0u : 16u));
    }
}
static void wait_ms(void) {
    while (!(REG(SYSTICK) & BIT(16))) {}
}
#if INPUT_MODE == 2
static int busy(uint32_t bits) {
    for (unsigned i = 0; i < 50000u; ++i)
        if (!(REG(ADC1+8u) & bits)) return 0;
    return 1;
}
static int init_adc(void) {
    config(INPUT_PIN, 0u);
    REG(ADC1+8u) = 1u;
    wait_ms();
    REG(ADC1+8u) |= BIT(3);
    if (busy(BIT(3))) return 0;
    REG(ADC1+8u) |= BIT(2);
    if (busy(BIT(2))) return 0;
    REG(ADC1+16u) = 7u << (3u * INPUT_CH);
    REG(ADC1+52u) = INPUT_CH;
    REG(ADC1+8u) = 1u | (7u << 17) | BIT(20);
    return 1;
}
#endif
static int sample(void) {
#if INPUT_MODE == 1
    const Pin in = { INPUT_PIN };
    return (REG(in.bank+8u) & BIT(in.pin)) ? 0 : 1;
#elif INPUT_MODE == 2
    REG(ADC1+8u) |= BIT(22);
    for (unsigned i = 0; i < 20000u; ++i)
        if (REG(ADC1) & 2u) return (int)(REG(ADC1+76u) & 4095u);
    return -1;
#else
    return 0;
#endif
}
int main(void) {
    REG(0x40021018u) |= BIT(2) | BIT(3);
    REG(SYSTICK+4u) = 7999u;
    REG(SYSTICK+8u) = 0u;
    REG(SYSTICK) = 5u;
    drive(0u);
    for (unsigned i=0; i<CHANNELS; ++i) config(leds[i].bank,leds[i].pin,2u);
    int ok=1;
#if INPUT_MODE == 1
    const Pin in = { INPUT_PIN };
    REG(in.bank+16u)=BIT(in.pin);
    config(INPUT_PIN,8u);
#elif INPUT_MODE == 2
    REG(0x40021018u) |= BIT(9);
    ok=init_adc();
#endif
    unsigned state=0u, held=0u;
    for (;;) {
        uint32_t mask = ok ? steps[state].mask : 0;
        drive(mask);
        int input = ok ? sample() : -1;
        if (input < 0) {
            ok=0;
            drive(0);
            bench_report(0xb30000ffu,0u,0u);
        } else {
            bench_report(0xb3000000u | state,(uint32_t)input,mask);
            Step s = steps[state];
            int advance=0;
            if (s.event<3u) {
                if (s.event==0u || ((s.event==1u)==(input!=0))) held += SAMPLE_MS;
                else held=0;
                advance = held>=s.value;
            } else advance = s.event==3u ? (uint32_t)input>=s.value : (uint32_t)input<=s.value;
            if (advance) {state=s.next; held=0;}
        }
        for (unsigned j=0;j<SAMPLE_MS;++j) wait_ms();
    }
}
'''
