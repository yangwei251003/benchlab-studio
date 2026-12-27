/* ESP32-C3-DevKitM-1. No radio/USB stack or project-supplied C++ library.
   Keep GPIO2/8/9 (strapping), 18/19 (USB) and 20/21 (UART) free. */
#include <Arduino.h>
extern "C" {
#include "io.h"
extern volatile uint8_t bench_bus[120];
void bench_tick(uint32_t elapsed_ms);
}
#if !CONFIG_IDF_TARGET_ESP32C3 || IO_FAMILY != 32
#error Expected ESP32-C3
#endif
#if IO_HAS_OLED
#include <Wire.h>
static bool bus_ok;
#endif
static const uint8_t senses[] = IO_SENSE_PINS;
#if IO_NLED
static const uint8_t lamps[] = IO_LIGHT_PINS;
#endif
#if IO_HAS_SERVO
static bool pwm_ok;
#endif
static uint32_t deadline, elapsed_ms;
static bool started;

void setup() {
    for (uint8_t i=0; i<IO_NINPUT; ++i) pinMode(senses[i], INPUT);
#if IO_NLED
    for (uint8_t i=0; i<IO_NLED; ++i) {
        pinMode(lamps[i], OUTPUT); digitalWrite(lamps[i], LOW);
    }
#endif
#if IO_HAS_SERVO
    pwm_ok = ledcAttach(IO_PWM, 50, 14);
    if (pwm_ok) ledcWrite(IO_PWM, 0);
#endif
#if IO_HAS_OLED
    bus_ok = Wire.begin(IO_SDA, IO_SCL, 100000);
    Wire.setTimeOut(4);
#endif
    deadline = micros();
}

void loop() {
    const uint32_t now = micros();
    if ((int32_t)(now - deadline) < 0) { delay(1); return; }
    const uint32_t late = now - deadline;
    // Advance by missing slots without synthesizing samples or bursts.
    if (late >= 10000UL) {
        if (started) elapsed_ms += (late / 10000UL) * 10UL;
        deadline = now;
    }
    deadline += 10000UL;
    uint16_t levels = 0;
    for (uint8_t i=0; i<IO_NINPUT; ++i)
        if (digitalRead(senses[i])) levels |= (uint16_t)1 << i;
    bench_bus[0] = levels; bench_bus[1] = levels >> 8;
    bench_tick(elapsed_ms);
    started = true;
    elapsed_ms += 10UL;
#if IO_NLED
    for (uint8_t i=0; i<IO_NLED; ++i) digitalWrite(lamps[i], (bench_bus[13] >> i) & 1);
#endif
#if IO_HAS_SERVO
    // 50 Hz, rounded to the nearest of 16384 duty steps.
    uint32_t pulse = bench_bus[14] | ((uint32_t)bench_bus[15] << 8);
    if (pwm_ok) ledcWrite(IO_PWM, (pulse * 16384UL + 10000UL) / 20000UL);
#endif
#if IO_HAS_OLED
    for (unsigned i = 83; i < 83u + bench_bus[82];) {
        const uint8_t n = bench_bus[i++];
        if (!bus_ok || n < 3 || i+n > sizeof(bench_bus)) { bench_bus[2] = 0; break; }
        Wire.beginTransmission((uint8_t)(bench_bus[i++] >> 1));
        for (uint8_t k=1; k<n; ++k) Wire.write(bench_bus[i++]);
        bench_bus[2] = (Wire.endTransmission() == 0);
        if (!bench_bus[2]) break;
    }
#endif
}
