#include "bench.h"
/* Safe starter for an empty lab. No GPIO output. 8 MHz HSI after reset. */
int main(void) {
    REG(0xE000E014)=7999;
    REG(0xE000E018)=0;
    REG(0xE000E010)=5;
    for (;;) {
        bench_report(0,0,0);
        for (int i=0; i<250; ++i) while (!(REG(0xE000E010)&65536u)) {}
    }
}
