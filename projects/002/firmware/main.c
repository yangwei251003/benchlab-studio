/* BenchLab 002. STM32F103C8T6 / CBT6. HSI 8 MHz. BOOT0=0.
 * Main supply is one protected 5 V rail; physically interrupt actuator power.
 * No USB power in parallel. No output until a fresh press in READY.
 */
#include "agv.h"
#include "bench.h"
#define RCC 0x40021000u
#define PA 0x40010800u
#define PB 0x40010c00u
#define ADC 0x40012400u
#define T1 0x40012c00u
#define T2 0x40000000u
#define T3 0x40000400u
#define T4 0x40000800u
#define UART 0x40013800u
#define P(b,n) (1u<<(n))
#define B(n) (1u<<(n))
#define MS ((uint16_t)REG(T2+0x24))
static AgvState state;
static volatile uint16_t pulse, updated, rise;
static volatile unsigned has_rise, have_pulse;
static uint8_t frame[1024];
static uint32_t oled_ready;
extern uint32_t oled_tick(const AgvState *s,uint8_t *frame,uint32_t now);

static void pin(uint32_t port,int index,uint32_t mode) {
    uint32_t shift=4*(index&7);
    uint32_t addr=port+(index>=8?4:0);
    REG(addr)=(REG(addr)&~(15u<<shift))|(mode<<shift);
}
static void timer(uint32_t timer,uint32_t div,uint32_t period) {
    REG(timer+0x28)=div-1;
    REG(timer+0x2c)=period-1;
    REG(timer+0x14)=1;
    REG(timer+0x10)=0;
    REG(timer)=1;
}
/* TI3: CH3 records rising edges, CH4 records falling edges at one tick per us. */
void TIM4_IRQHandler(void) {
    uint32_t f=REG(T4+0x10);
    if(f&(B(11)|B(12))) { REG(T4+0x10)=0; has_rise=have_pulse=0;return; }
    if(f&B(3)) { rise=(uint16_t)REG(T4+0x3c);has_rise=1; }
    if(f&B(4)){
        uint16_t falling=(uint16_t)REG(T4+0x40);
        if(has_rise){ pulse=(uint16_t)(falling-rise);updated=MS;have_pulse=1; }
        has_rise=0;
    }
}
static void setup(void){
    REG(RCC+0x18)|=B(0)|B(2)|B(3)|B(9)|B(11)|B(14);
    REG(RCC+0x1c)|=7;
    (void)REG(RCC+0x18);
    /* PB10 STBY held low even while peripherals are being configured. */
    REG(PB+0x10)=(B(0)|B(1)|B(10)|B(12)|B(13))<<16;
    pin(PB,10,2);
    pin(PB,0,2);pin(PB,1,2);pin(PB,12,2);pin(PB,13,2);
    REG(PB+0x10)=B(5)|B(9)|B(11)|B(14)|B(15)|B(6)|B(7);
    pin(PB,5,8);pin(PB,9,8);pin(PB,11,8);pin(PB,14,8);pin(PB,15,8);
    pin(PB,6,6);pin(PB,7,6); /* open drain. External pullups on the OLED to 3V3 */
    pin(PB,8,8); /* pulled LOW. Missing pulses are a fault */
    for(int k=0;k<5;k++) pin(PA,k,0);
    timer(T2,8000,65536);
    REG(T3+0x18)=0x6868; REG(T3+0x20)=0x11;
    REG(T3+0x34)=0;REG(T3+0x38)=0;
    timer(T3,1,500); /* 16 kHz */
    pin(PA,6,10);pin(PA,7,10);
    REG(T1+0x18)=0x68;REG(T1+0x20)=1;REG(T1+0x34)=0;REG(T1+0x44)=B(15);
    timer(T1,8,20000);pin(PA,8,10);
    REG(T4+0x1c)=0x0201;REG(T4+0x20)=0x3100;
    timer(T4,8,65536);
    REG(T4+0x0c)=B(3)|B(4);
    REG(0xe000e100)=B(30);
    REG(UART+8)=69; REG(UART+0x0c)=B(13)|B(3);pin(PA,9,10);
    REG(ADC+8)=1;
    /* RM0008 11.4: wait at least two ADC clocks after ADON. */
    for(volatile int j=0;j<200;j++){}
    uint16_t begin=MS;
    REG(ADC+0x08)|=B(3);
    while(REG(ADC+0x08)&B(3))if((uint16_t)(MS-begin)>25)break;
    REG(ADC+0x08)|=B(2);
    while(REG(ADC+0x08)&B(2))if((uint16_t)(MS-begin)>25)break;
    if((uint16_t)(MS-begin)>25){state.stage=FAULT;state.fault=F_ADC;}
    REG(ADC+0x10)=0x7fff;
    REG(ADC+0x08)=1u|(7u<<17)|B(20);
    /* Independent watchdog, ~0.8 s at 40 kHz. STBY drops on reset. */
    REG(0x40003000)=0x5555; REG(0x40003004)=3;REG(0x40003008)=999;
    REG(0x40003000)=0xaaaa;REG(0x40003000)=0xcccc;
}
static void sample(AgvInput *in){
    uint32_t pins=REG(PB+8);
    in->flags=(!(pins&B(11))?KEY:0)|(!(pins&B(14))?BOTTOM:0)|
       (!(pins&B(15))?TOP:0)|(!(pins&B(9))?CARGO:0)|((pins&B(5))?STOP:0);
    __asm volatile("cpsid i":::"memory");
    unsigned dt=(uint16_t)(MS-updated),width=pulse,ok=have_pulse;
    __asm volatile("cpsie i":::"memory");
    in->mm=(ok && dt<65)?range_mm(width):0;
    if(in->mm) in->flags|=RANGING;
    for(unsigned ch=0;ch<5;ch++){
        REG(ADC+0x34)=ch;
        REG(ADC+0x08)|=B(22);
        uint16_t t=MS;
        while(!(REG(ADC)&2)){
            if((uint16_t)(MS-t)>1) {
                in->flags|=BAD_ADC;
                for(;ch<5;ch++)in->adc[ch]=0;
                return;
            }
        }
        in->adc[ch]=REG(ADC+0x4c)&4095;
    }
}
static void output(const AgvState *s) {
    int kill=(REG(PB+8)&B(5))||s->fault;
    REG(T1+0x34)=kill?0:s->servo;
    if(kill||(!s->left&&!s->right)){
        REG(PB+0x10)=B(10)<<16;
        REG(T3+0x34)=0;REG(T3+0x38)=0;
    }else{
        REG(PB+0x10)=B(0)|B(12)|((B(1)|B(13))<<16);
        REG(T3+0x34)=s->left/2;REG(T3+0x38)=s->right/2;
        REG(PB+0x10)=B(10);
    }
}
static char tx[128];
static unsigned sent,queued;
static void tx_tick(void){
    if(sent<queued&&(REG(UART)&128))REG(UART+4)=(uint8_t)tx[sent++];
}
static void put(char c){if(queued<sizeof(tx))tx[queued++]=c;}
static void report(const AgvInput *in){
    unsigned fields[]={state.ms,state.stage,state.fault,state.flags,state.distance,
        state.mask,state.left,state.right,state.servo,state.markers,oled_ready,
        in->adc[0],in->adc[1],in->adc[2],in->adc[3],in->adc[4],
        state.pause,state.blocked,state.ready,state.word};
    /* The 32-byte BenchLab mailbox has 8 bytes available for raw 12-bit ADC. */
    volatile uint32_t *box=(volatile uint32_t *)0x20000000;
    box[0]=0;
    box[6]=in->adc[0] | (in->adc[1]<<12) | (in->adc[2]<<24);
    box[7]=(in->adc[2]>>8) | (in->adc[3]<<4) | (in->adc[4]<<16);
    bench_report(0xA6800000u|(state.ready<<19)|(state.blocked<<18)|(state.pause<<17)|
        (oled_ready<<16)|(state.fault<<8)|state.stage,
        state.distance|(state.mask<<16)|(state.markers<<24)|
        ((state.flags&7u)<<21)|((state.flags&0xf8u)<<23),
        state.left|(state.right<<10)|(state.servo<<20));
    /* UART is serviced in idle slots. A blocked TX never delays a motor update. */
    if(sent<queued)return;
    sent=queued=0;
    const char *tag="BL2";
    while(*tag)put(*tag++);
    for(unsigned i=0;i<sizeof(fields)/sizeof(fields[0]);i++){
        char out[12];unsigned n=0,x=fields[i];
        put(',');
        do{out[n++]=(char)('0'+x%10);x/=10;}while(x);
        while(n)put(out[--n]);
    }
    put('\n');
}
int main(void){
    setup();
    uint16_t last=MS;
    unsigned count=0;
    for(;;){
        if(REG(PB+8)&B(5)) {REG(PB+0x10)=B(10)<<16; REG(T1+0x34)=0;}
        uint16_t now=MS;
        if((uint16_t)(now-last)<STEP_MS){tx_tick();continue;}
        AgvInput input;
        sample(&input);
        if((uint16_t)(now-last)>STEP_MS+4) input.flags|=LATE;
        last=now;
        agv_step(&state,&input);
        output(&state);
        if(++count>=20){count=0;report(&input);}
        else oled_ready=oled_tick(&state,frame,state.ms);
        REG(0x40003000)=0xaaaa;
    }
}
