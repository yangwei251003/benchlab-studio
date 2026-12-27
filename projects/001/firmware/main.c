/* BenchLab 001 | STM32F103C8/CB, boot from internal flash, HSI 8 MHz.
 * PB5 open drain. One DS18B20+ per reader. DQ has an external 4.7k to 3V3.
 * No parasitic power, EEPROM writes, or changes to the previous project.
 */
#include "bench.h"
#define DQ (1u << 5)
#define PIN (REG(0x40010C08) & DQ)
#define SET(x) (REG(0x40010C10)=(x))
#define TIMER ((uint16_t)REG(0x40000024))
static inline __attribute__((always_inline)) void wait_us(uint16_t start, uint16_t n) {
    while ((uint16_t)(TIMER - start)<n) {}
}
static int ow_reset(void) {
    SET(DQ);
    wait_us(TIMER,15);
    if (!PIN) return 3;
    SET(DQ << 16);
    wait_us(TIMER,510);
    SET(DQ);
    uint16_t t=TIMER;
    wait_us(t,67);
    int present=!PIN;
    wait_us(t,490);
    if (!PIN) return 3;
    return present ? 0 : 1;
}
static void command(uint8_t val) {
    for (unsigned i=0;i<8;i++,val>>=1) {
        SET(DQ << 16);
        uint16_t t=TIMER;
        wait_us(t, (val&1) ? 5 : 64);
        SET(DQ);
        wait_us(t,75);
    }
}
static uint8_t read_byte(void) {
    uint8_t v=0;
    for (unsigned i=0;i<8;i++) {
        SET(DQ << 16);
        uint16_t t=TIMER;
        wait_us(t,3);
        SET(DQ);
        wait_us(t,10);
        if (PIN) v |= 1u << i;
        wait_us(t,72);
    }
    return v;
}
static uint8_t crc8(const uint8_t *buf, unsigned size) {
    uint8_t c=0;
    while (size--) {
        c^=*buf++;
        for (int n=8;n;n--) c=(c>>1)^((c&1)?0x8C:0);
    }
    return c;
}
static uint32_t pack(const uint8_t *p) {
    return p[0] | ((uint32_t)p[1]<<8) | ((uint32_t)p[2]<<16) | ((uint32_t)p[3]<<24);
}
int main(void) {
    REG(0x40021018)|=8u;
    REG(0x4002101C)|=1u;
    (void)REG(0x4002101C);
    /* TIM2 1 MHz free running, wrap 65.536 ms */
    REG(0x40000028)=7;
    REG(0x4000002C)=65535;
    REG(0x40000014)=1;
    REG(0x40000000)=1;
    SET(DQ);
    REG(0x40010C00)=(REG(0x40010C00)&~(15u<<20))|(6u<<20);
    for (;;) {
        uint8_t rom[8]={0};
        int state=ow_reset();
        if (!state) {
            command(0x33);
            for (int i=0;i<8;i++) rom[i]=read_byte();
            if (crc8(rom,7)!=rom[7]) state=2;
            else if (rom[0]!=0x28) state=4;
            else state=5;
        }
        bench_report(state,pack(rom),pack(rom+4));
        for (int i=0;i<5;i++) wait_us(TIMER,50000);
    }
}
