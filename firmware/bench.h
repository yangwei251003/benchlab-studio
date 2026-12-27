#pragma once
#include <stdint.h>
#define REG(x) (*(volatile uint32_t *)(x))
/* Aligned 24-byte SWD sample. Publish seq last, reject torn snapshots. */
static inline void bench_report(uint32_t state, uint32_t low, uint32_t high) {
    static uint32_t count;
    volatile uint32_t *box = (volatile uint32_t *)0x20000000;
    box[0] = 0;
    box[1] = ++count;
    box[2] = state;
    box[3] = low;
    box[4] = high;
    box[5] = count;
    __asm volatile("dmb":::"memory");
    box[0] = 0x314C4245;
}
