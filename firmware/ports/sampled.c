/* Board-independent 10 ms tick. The same compiled function is executed on the
 * physical board and in the target CPU harness. Only the pin/bus boundary differs.
 * All fields are little endian, independent of AVR and Arm struct alignment.
 *   0 input GPIO levels (bit i = input i high), 2 last display ACK
 *   3 rejected command, 4 sequence, 8 active mask, 10 filtered mask,
 *   12 state, 13 lamps, 14 pulse, 16 value, 18..81 screen characters,
 *   82 bus packet bytes, 83..115 length-prefixed address + control + data.
 *   116..117 optional ADC code, 118..119 echoed code (one sample per tick).
 */
#include "io.h"

#define EXPOSE __attribute__((used, externally_visible))
EXPOSE volatile uint8_t bench_bus[120];
#if IO_NINPUT
static const struct { uint8_t pin, invert, samples; } inputs[] = IO_CHANNELS;
static uint8_t counts[IO_NINPUT];
#endif
static uint16_t qualified;
#if IO_HAS_RAW || IO_NINPUT
static uint16_t snapshot;
#endif
#if IO_HAS_POT
uint16_t io_adc(void) {
    return bench_bus[116] | ((uint16_t)bench_bus[117] << 8);
}
#endif
static uint32_t sequence;
static Output frame;
#if IO_HAS_RAW
uint32_t io_raw(void) { return snapshot; }
#endif
static void put16(uint8_t at, uint16_t v) {
    bench_bus[at] = (uint8_t)v;
    bench_bus[at+1] = (uint8_t)(v >> 8);
}
static void sample(void) {
#if IO_NINPUT
    uint16_t levels = bench_bus[0] | ((uint16_t)bench_bus[1] << 8);
    snapshot = 0;
    for (unsigned i = 0; i < IO_NINPUT; ++i) {
        uint16_t bit = (uint16_t)1 << i;
        if (!!(levels & bit) != inputs[i].invert) snapshot |= bit;
        if (!((snapshot ^ qualified) & bit)) counts[i] = 0;
        else if (++counts[i] >= inputs[i].samples) {
            qualified ^= bit;
            counts[i] = 0;
        }
    }
#endif
}
unsigned io_online(void) { return IO_HAS_OLED && bench_bus[2]; }

/* @text */

#if IO_HAS_OLED
/* @font */

static void packet(uint8_t command, const uint8_t *p, uint8_t n) {
    uint8_t pos = 83 + bench_bus[82];
    if (n + 3u > 116u - pos) { bench_bus[3] = 1; return; }
    bench_bus[pos++] = n + 2;
    bench_bus[pos++] = IO_ADDRESS << 1;
    bench_bus[pos++] = command;
    for (uint8_t i = 0; i < n; ++i) bench_bus[pos++] = p[i];
    bench_bus[82] = pos - 83;
}
static void present(void) {
    /* No full pixel shadow in SRAM. One 16-column page fragment per tick.
       Keep the screen dark until all 8 pages have been initialized. */
    static uint8_t cursor, initialized, cleared, retry;
    static char scan[64];
    if (initialized && !io_online()) {
        initialized = 0; retry = 79;
    }
    if (retry) { --retry; return; }
    if (!initialized) {
        static const uint8_t init[] = {0xae,0xd5,0x80,0xa8,0x3f,0xd3,0,0x40,0x8d,0x14,
            0x20,2,0xa1,0xc8,0xda,0x12,0x81,0x7f,0xd9,0xf1,0xdb,0x40,0xa4,0xa6};
        packet(0, init, sizeof(init));
        cursor = cleared = 0; initialized = 1;
        return;
    }
    /* Freeze the text at the start of each pass. A changing counter must not
       contribute the tens digit from one sample and units from another. */
    if (!cursor)
        for (uint8_t i = 0; i < sizeof(scan); ++i) scan[i] = (char)bench_bus[18+i];
    uint8_t page = cursor/8u, x = (cursor%8u)*16u;
    uint8_t address[] = {(uint8_t)(0xb0u+page),0,(uint8_t)(0x10u+x/16u)}, buf[16];
    for (unsigned k = 0; k < 16; ++k)
        buf[k] = (page&1u) ? 0 : column(scan[page*8+(x+k)/8], k%8u);
    packet(0, address, 3);
    packet(0x40, buf, sizeof(buf));
    ++cursor;
    if (cleared && !(cursor%8u)) cursor += 8;
    if (cursor >= 64) {
        cursor = 0;
        if (!cleared) {
            const uint8_t on = 0xaf;
            packet(0, &on, 1);
            cleared = 1;
        }
    }
}
#endif

EXPOSE __attribute__((noinline,noclone)) void bench_tick(uint32_t elapsed_ms) {
    sample();
    frame.state = 0; frame.leds = 0; frame.value = 0; frame.servo_us = 0;
#if IO_HAS_OLED
    for (unsigned r = 0; r < 4; ++r) io_line(&frame, r, "");
#endif
    control(elapsed_ms, qualified, &frame);
    ++sequence;
    uint8_t invalid = frame.leds >= (1u << IO_NLED);
    if (frame.servo_us && (!IO_HAS_SERVO || frame.servo_us < 1000 || frame.servo_us > 2000))
        invalid = 1;
    bench_bus[3] = invalid;
    put16(4, sequence); put16(6, sequence >> 16);
#if IO_NINPUT
    put16(8, snapshot);
#else
    put16(8, 0);
#endif
    put16(10, qualified);
#if IO_HAS_POT
    put16(118, io_adc());
#endif
    bench_bus[12] = frame.state; bench_bus[13] = invalid ? 0 : frame.leds;
    put16(14, invalid ? 0 : frame.servo_us); put16(16, frame.value);
    bench_bus[82] = 0;
#if IO_HAS_OLED
    for (uint8_t r = 0; r < 4; ++r) {
        uint8_t done = 0;
        for (uint8_t c = 0; c < 16; ++c) {
            if (!frame.text[r][c]) done = 1;
            bench_bus[18+r*16+c] = done ? ' ' : frame.text[r][c];
        }
    }
    present();
#endif
}
