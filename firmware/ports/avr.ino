/* BenchLab adapter, classic 16 MHz AVR only. D0/D1, D13 remain untouched. */
#include <Arduino.h>
extern "C" {
#include "io.h"
extern volatile uint8_t bench_bus[120];
void bench_tick(uint32_t elapsed_ms);
}
#if IO_HAS_OLED
#include <Wire.h>
#endif
#if F_CPU != 16000000UL
#error Expected a 16 MHz board
#endif
#if (IO_FAMILY == 328 && !defined(__AVR_ATmega328P__)) || (IO_FAMILY == 2560 && !defined(__AVR_ATmega2560__))
#error Board and pin assignment do not match
#endif
#if IO_NINPUT
static const uint8_t senses[] = IO_SENSE_PINS;
#endif
#if IO_NLED
static const uint8_t lamps[] = IO_LIGHT_PINS;
#endif
static uint32_t deadline, elapsed_ms;
static bool started;

void setup() {
#if IO_NINPUT
    for (uint8_t i=0; i<IO_NINPUT; ++i) pinMode(senses[i], INPUT);
#endif
#if IO_HAS_POT
    static_assert((IO_FAMILY == 328 && IO_POT == A3) || (IO_FAMILY == 2560 && IO_POT == A0), "ADC pin");
    pinMode(IO_POT, INPUT);
    analogRead(IO_POT); // settle after channel selection
#endif
#if IO_NLED
    for (uint8_t i=0; i<IO_NLED; ++i) {
        digitalWrite(lamps[i], LOW); pinMode(lamps[i], OUTPUT);
    }
#endif
#if IO_HAS_SERVO
    // OC1A, Timer1 phase/frequency correct PWM (mode 8). 2 MHz / (2 * 20000).
    static_assert((IO_FAMILY == 328 && IO_PWM == 9) || (IO_FAMILY == 2560 && IO_PWM == 11), "OC1A pin");
    digitalWrite(IO_PWM, LOW); pinMode(IO_PWM, OUTPUT);
    TCCR1B = 0; TCCR1A = 0; TCNT1 = 0; ICR1 = 20000; OCR1A = 0;
    TCCR1A = _BV(COM1A1); TCCR1B = _BV(WGM13) | _BV(CS11);
#endif
#if IO_HAS_OLED
    static_assert(IO_SDA == SDA && IO_SCL == SCL, "I2C pins");
    Wire.begin();
    Wire.setClock(100000UL);
    Wire.setWireTimeout(3500UL, true);
#endif
    deadline = micros();
}

void loop() {
    const uint32_t now = micros();
    if ((int32_t)(now - deadline) < 0) return;
    const uint32_t late = now - deadline;
    // Advance by missing slots without synthesizing samples or bursts.
    if (late >= 10000UL) {
        if (started) elapsed_ms += (late / 10000UL) * 10UL;
        deadline = now;
    }
    deadline += 10000UL;
    uint16_t levels = 0;
#if IO_NINPUT
    for (uint8_t i=0; i<IO_NINPUT; ++i)
        if (digitalRead(senses[i])) levels |= (uint16_t)1 << i;
#endif
#if IO_HAS_POT
    uint16_t code = analogRead(IO_POT);
    bench_bus[116] = code; bench_bus[117] = code >> 8;
#endif
    bench_bus[0] = levels; bench_bus[1] = levels >> 8;
    bench_tick(elapsed_ms);
    started = true;
    elapsed_ms += 10UL;
#if IO_NLED
    for (uint8_t i=0; i<IO_NLED; ++i) digitalWrite(lamps[i], (bench_bus[13] >> i) & 1);
#endif
#if IO_HAS_SERVO
    OCR1A = (uint16_t)bench_bus[14] | ((uint16_t)bench_bus[15] << 8);
#endif
#if IO_HAS_OLED
    for (uint8_t i = 83; i < 83 + bench_bus[82];) {
        const uint8_t n = bench_bus[i++];
        if (n < 3 || i+n > sizeof(bench_bus)) { bench_bus[2] = 0; break; }
        Wire.beginTransmission(bench_bus[i++] >> 1);
        for (uint8_t k=1; k<n; ++k) Wire.write(bench_bus[i++]);
        bench_bus[2] = (Wire.endTransmission() == 0);
        if (!bench_bus[2]) break;
    }
#endif
}
