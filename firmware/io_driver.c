/* BenchLab F103 teaching instrument, HSI 8 MHz after reset.
 * One owner for registers. The application supplies control() in logic.c. */
#include "bench.h"
#include "io.h"

#define GPIOA 0x40010800u
#define GPIOB 0x40010c00u
#define R2 0x40021018u
#define R1 0x4002101cu
#define T2 0x40000000u
#define T3 0x40000400u

static const struct { uint8_t pin, invert, samples; } inputs[] = IO_CHANNELS;
static uint8_t counts[IO_NINPUT];
static uint32_t qualified, acknowledged;
static Output frame;
/* Diagnostic surface is read from the ELF symbol; bus is tested independently. */
volatile char io_surface[4][17];

static void mode(unsigned pin, unsigned nibble) {
    unsigned address = (pin >= 16 ? GPIOB : GPIOA) + (pin & 8 ? 4 : 0);
    unsigned n = (pin & 7) * 4;
    REG(address) = (REG(address) & ~(15u << n)) | (nibble << n);
}

static uint32_t sample(void) {
    uint32_t levels = (REG(GPIOA+8) & 65535u) | (REG(GPIOB+8) << 16);
    for (unsigned i=0; i<IO_NINPUT; ++i) {
        unsigned active = ((levels >> inputs[i].pin) & 1u) ^ inputs[i].invert;
        if (active == ((qualified >> i) & 1u)) counts[i] = 0;
        else if (++counts[i] >= inputs[i].samples) {
            qualified ^= 1u << i;
            counts[i] = 0;
        }
    }
    return qualified;
}

void io_char(Output *out, unsigned row, unsigned col, char ch) {
    if (row < 4 && col < 16) out->text[row][col] = ch;
}
void io_line(Output *out, unsigned row, const char *s) {
    if (row < 4 && s) {
        for (unsigned i=0; i<16; ++i) out->text[row][i] = *s ? *s++ : ' ';
        out->text[row][16] = 0;
    }
}
void io_num(Output *out, unsigned row, unsigned col, unsigned value) {
    char digits[10];
    unsigned n=0;
    do {digits[n++] = '0' + value%10u; value /= 10u;} while (value);
    while (n && col<16) io_char(out,row,col++,digits[--n]);
}
unsigned io_online(void) {return acknowledged;}

#if IO_HAS_OLED
/* PB6/7, open drain. Bounded software transfers. External pull-ups to 3V3. */
#define SCL (1u<<6)
#define SDA (1u<<7)
static void line(uint32_t pin, unsigned up) {
    REG(GPIOB+16) = up ? pin : pin << 16;
    for (volatile unsigned i=0; i<3; ++i) __asm volatile("nop");
}
static int send_byte(unsigned byte) {
    for (int i=7; i>=0; --i) {
        line(SDA,(byte>>i)&1u);
        line(SCL,1);
        line(SCL,0);
    }
    line(SDA,1);
    line(SCL,1);
    unsigned ok=(REG(GPIOB+8)&(SDA|SCL))==SCL;
    line(SCL,0);
    return ok;
}
static int packet(unsigned control_byte, const uint8_t *bytes, unsigned n) {
    line(SDA,1);
    line(SCL,1);
    if ((REG(GPIOB+8)&(SCL|SDA))!=(SCL|SDA)) return 0;
    line(SDA,0);
    line(SCL,0);
    int ok=send_byte(0x78u) && send_byte(control_byte);
    for (unsigned i=0; ok && i<n; ++i) ok=send_byte(bytes[i]);
    line(SDA,0);
    line(SCL,1);
    line(SDA,1);
    return ok;
}
/* Original 5 x 7 glyphs, low bit at the top. */
static uint8_t column(char c, unsigned x) {
    static const char keys[]=" 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ:.-/+=!?[]_%*<>";
    static const uint8_t ink[][5]={
        {0,0,0,0,0},
        {62,81,73,69,62},{0,66,127,64,0},{98,81,73,73,70},{33,65,73,77,51},
        {24,20,18,127,16},{39,69,69,69,57},{62,73,73,73,48},{1,113,9,5,3},
        {54,73,73,73,54},{6,73,73,73,62},
        {126,9,9,9,126},{127,73,73,73,54},{62,65,65,65,34},{127,65,65,34,28},
        {127,73,73,73,65},{127,9,9,9,1},{62,65,73,73,58},{127,8,8,8,127},
        {0,65,127,65,0},{32,64,65,63,1},{127,8,20,34,65},{127,64,64,64,64},
        {127,2,12,2,127},{127,2,4,8,127},{62,65,65,65,62},{127,9,9,9,6},
        {62,65,81,33,94},{127,9,25,41,70},{38,73,73,73,50},{1,1,127,1,1},
        {63,64,64,64,63},{31,32,64,32,31},{127,32,24,32,127},{99,20,8,20,99},
        {3,4,120,4,3},{97,81,73,69,67},
        {0,0,36,0,0},{0,0,64,0,0},{8,8,8,8,8},{64,48,8,6,1},
        {8,8,62,8,8},{20,20,20,20,20},{0,0,95,0,0},{2,1,81,9,6},
        {0,127,65,65,0},{0,65,65,127,0},{64,64,64,64,64},
        {67,51,8,102,97},{20,8,62,8,20},{8,20,34,65,0},{0,65,34,20,8}
    };
    _Static_assert(sizeof(ink)/5 == sizeof(keys)-1,"font size");
    if (x==0 || x>5) return 0;
    for (unsigned i=0; keys[i]; ++i) if (keys[i]==c) return ink[i][x-1];
    return 0x7f;
}

static int present(void) {
    static uint8_t initialized, cursor, cleared, cache[1024];
    static const uint8_t init[]={0xae,0xd5,0x80,0xa8,0x3f,0xd3,0,0x40,0x8d,0x14,
        0x20,2,0xa1,0xc8,0xda,0x12,0x81,0x7f,0xd9,0xf1,0xdb,0x40,0xa4,0xa6};
    if (!initialized) {
        cursor=0; cleared=0;
        initialized=packet(0,init,sizeof(init));
        return initialized;
    }
    /* A fixed upper bound on work per tick keeps input polling independent of the screen.
       Clear all display RAM before lighting the panel. Scan four visible rows thereafter. */
    unsigned page=cursor/8u, x=(cursor%8u)*16u;
    uint8_t address[]={0xb0u+page,0u,0x10u+x/16u}, buf[16];
    unsigned changed=!cleared;
    for (unsigned k=0;k<16;++k) {
        buf[k]=(page&1u) ? 0 : column(io_surface[page/2][(x+k)/8],k%8u);
        if (cache[page*128+x+k]!=buf[k]) changed=1;
    }
    int ok=1;
    if (changed) {
        ok=packet(0,address,3) && packet(0x40,buf,16);
        if (ok) for (unsigned k=0;k<16;++k) cache[page*128+x+k]=buf[k];
    }
    ++cursor;
    if (cleared && (cursor%8u)==0) cursor+=8;
    if (cursor>=64) {
        cursor=0;
        const uint8_t on=0xaf;
        ok=ok && packet(0,&on,1);
        if (ok) cleared=1;
    }
    if (!ok) initialized=0;
    return ok;
}
#endif

int main(void) {
    REG(R2) |= (1u<<2)|(1u<<3);
    REG(R1) |= 2u | IO_HAS_SERVO;
    for (unsigned i=0;i<IO_NINPUT;++i) mode(inputs[i].pin,4u);
#if IO_NLED
    REG(GPIOB+16)=((1u<<IO_NLED)-1u)<<28;
    for (unsigned i=0;i<IO_NLED;++i) mode(28+i,2u);
#endif
#if IO_HAS_SERVO
    REG(T2+0x28)=7;
    REG(T2+0x2c)=19999;
    REG(T2+0x34)=0;
    REG(T2+0x18)=(6u<<4)|(1u<<3);
    REG(T2+0x20)=1;
    REG(T2+0x14)=1;
    REG(T2)=0x81;
    mode(0,10);
#endif
#if IO_HAS_OLED
    REG(GPIOB+16)=SCL|SDA;
    mode(22,6); mode(23,6);
    unsigned wait=8;
#endif
    REG(T3+0x28)=7;
    REG(T3+0x2c)=9999;
    REG(T3+0x14)=1;
    REG(T3+0x10)=0;
    REG(T3)=1;
    uint32_t now=0;
    for (;;) {
        uint32_t active=sample();
        frame.state=0; frame.leds=0; frame.value=0; frame.servo_us=0;
        for (unsigned r=0;r<4;++r) io_line(&frame,r,"");
        control(now,active,&frame);
        unsigned invalid=frame.leds >= (1u<<IO_NLED);
        if (frame.servo_us && (!IO_HAS_SERVO || frame.servo_us<1000 || frame.servo_us>2000)) {
            invalid=1;
            frame.servo_us=0;
        }
#if IO_HAS_SERVO
        REG(T2+0x34)=frame.servo_us;
#endif
#if IO_NLED
        unsigned mask=(1u<<IO_NLED)-1;
        REG(GPIOB+16)=((frame.leds&mask)<<12)|((~frame.leds&mask)<<28);
#endif
        for (unsigned r=0;r<4;++r) {
            unsigned done=0;
            for (unsigned c=0;c<16;++c) {
                if (!frame.text[r][c]) done=1;
                io_surface[r][c]=done ? ' ' : frame.text[r][c];
            }
            io_surface[r][16]=0;
        }
#if IO_HAS_OLED
        if (wait) --wait;
        else if (!(acknowledged=present())) wait=79;
#endif
        bench_report(0x494f0000u | (invalid<<9) | (acknowledged<<8) | frame.state,
                     ((uint32_t)frame.value<<16)|active,((uint32_t)frame.leds<<16)|frame.servo_us);
        while (!(REG(T3+0x10)&1u)) {}
        REG(T3+0x10)=0;
        now+=10;
    }
}
