#include <stdint.h>
extern uint32_t _load, _data, _edata, _bss, _ebss;
int main(void);
static void halt(void) { for (;;) {} }
void TIM4_IRQHandler(void) __attribute__((weak,alias("halt")));
extern const uintptr_t vectors[76];
void Reset_Handler(void) {
    /* Select our own interrupt table when launched via a preserved first page. */
    *(volatile uint32_t *)0xE000ED08 = (uintptr_t)vectors;
    __asm volatile ("dsb\n isb" ::: "memory");
    uint32_t *p = &_data, *q = &_load;
    while (p < &_edata) *p++ = *q++;
    for (p = &_bss; p < &_ebss; p++) *p = 0;
    main();
    halt();
}
__attribute__((section(".vectors"),used))
const uintptr_t vectors[76] = {
    0x20005000, (uintptr_t)Reset_Handler, [2 ... 45] = (uintptr_t)halt,
    [46] = (uintptr_t)TIM4_IRQHandler, [47 ... 75] = (uintptr_t)halt
};
