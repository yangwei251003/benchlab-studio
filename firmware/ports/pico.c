/* Raspberry Pi Pico (RP2040) carrier. Logical GPIO numbers, not header positions. */
#include "io.h"
#include "pico/stdlib.h"
#include "hardware/clocks.h"
#include "hardware/i2c.h"
#include "hardware/pwm.h"
#if IO_HAS_POT
#include "hardware/adc.h"
#endif

#if !PICO_RP2040
#error Select the original Raspberry Pi Pico
#endif
extern volatile uint8_t bench_bus[120];
void bench_tick(uint32_t elapsed_ms);

int main(void) {
#if IO_HAS_POT
    adc_init();
    adc_gpio_init(IO_POT);
    adc_select_input(IO_POT - 26);
    (void)adc_read();
#endif
#if IO_NINPUT
    static const uint8_t senses[] = IO_SENSE_PINS;
    for (unsigned i = 0; i < IO_NINPUT; ++i) {
        gpio_init(senses[i]); gpio_set_dir(senses[i], GPIO_IN);
        gpio_disable_pulls(senses[i]); /* external pull-up */
    }
#endif
#if IO_NLED
    static const uint8_t lamps[] = IO_LIGHT_PINS;
    for (unsigned i = 0; i < IO_NLED; ++i) {
        gpio_init(lamps[i]); gpio_put(lamps[i], false); gpio_set_dir(lamps[i], GPIO_OUT);
    }
#endif
#if IO_HAS_SERVO
    unsigned slice = pwm_gpio_to_slice_num(IO_PWM);
    pwm_config pwm = pwm_get_default_config();
    pwm_config_set_clkdiv_int(&pwm, clock_get_hz(clk_sys) / 1000000u);
    pwm_config_set_wrap(&pwm, 19999);
    pwm_init(slice, &pwm, false);
    pwm_set_gpio_level(IO_PWM, 0); gpio_set_function(IO_PWM, GPIO_FUNC_PWM);
    pwm_set_enabled(slice, true);
#endif
#if IO_HAS_OLED
    _Static_assert((IO_SDA % 4) == 0 && IO_SCL == IO_SDA+1, "I2C0 pin pair");
    i2c_init(i2c0, 100000);
    gpio_set_function(IO_SCL, GPIO_FUNC_I2C); gpio_set_function(IO_SDA, GPIO_FUNC_I2C);
    gpio_disable_pulls(IO_SCL); gpio_disable_pulls(IO_SDA);
#endif
    uint64_t deadline = time_us_64();
    uint32_t elapsed_ms = 0;
    bool started = false;
    while (true) {
        uint64_t now = time_us_64();
        if (now >= deadline + 10000) {
            if (started) elapsed_ms += (uint32_t)((now - deadline) / 10000) * 10U;
            deadline = now;
        }
        uint16_t levels = 0;
#if IO_NINPUT
        uint32_t pins = gpio_get_all();
        for (unsigned i = 0; i < IO_NINPUT; ++i)
            levels |= ((pins >> senses[i]) & 1u) << i;
#endif
#if IO_HAS_POT
        uint16_t code = adc_read();
        bench_bus[116] = code; bench_bus[117] = code >> 8;
#endif
        bench_bus[0] = levels; bench_bus[1] = levels >> 8;
        bench_tick(elapsed_ms);
        started = true;
        elapsed_ms += 10U;
#if IO_NLED
        for (unsigned i = 0; i < IO_NLED; ++i)
            gpio_put(lamps[i], (bench_bus[13] >> i) & 1);
#endif
#if IO_HAS_SERVO
        pwm_set_gpio_level(IO_PWM, bench_bus[14] | ((uint16_t)bench_bus[15] << 8));
#endif
#if IO_HAS_OLED
        for (unsigned i = 83; i < 83u + bench_bus[82];) {
            unsigned n = bench_bus[i++];
            if (n < 3 || i+n > sizeof(bench_bus)) { bench_bus[2] = 0; break; }
            uint8_t address = bench_bus[i++] >> 1, msg[36];
            for (unsigned k = 0; k < n-1; ++k) msg[k] = bench_bus[i++];
            bench_bus[2] = (i2c_write_timeout_us(i2c0, address, msg, n-1, false, 3500) == (int)n-1);
            if (!bench_bus[2]) break;
        }
#endif
        deadline += 10000;
        sleep_until(from_us_since_boot(deadline));
    }
}
