#ifndef BENCH_AGV_H
#define BENCH_AGV_H
#include <stdint.h>
/* Shared fixed-step controller ABI. No pointer leaves the simulator. All distances mm. */
enum { READY, TO_PICK, LIFT, TO_DROP, LOWER, TO_HOME, DONE, FAULT, SERVICE };
enum { F_NONE,F_ESTOP,F_RANGE,F_LIMIT,F_HOME,F_LINE,F_LIFT,F_LOAD,
       F_LOST,F_RELEASE,F_STATION,F_TRAVEL,F_ADC,F_TIME,F_TRACK,F_SWITCH,F_CODE,F_BAR };
enum { KEY=1, BOTTOM=2, TOP=4, CARGO=8, STOP=16, RANGING=32, BAD_ADC=64, LATE=128 };
enum { STEP_MS=10, HOLD_MS=350, MIN_MM=220, CLEAR_MM=280,
       SERVO_LOW=1200, SERVO_HIGH=1800, SERVO_STEP=5,
       STATION_LIMIT=4500, MARK_HOLD=160, WHITE_LIMIT=120, DARK_LIMIT=2200 };
typedef struct { uint32_t flags,mm,adc[5]; } AgvInput;
typedef struct {
    uint32_t stage,fault,pause,blocked,left,right,servo,ready;
    uint32_t ms,age,clear,missing,onbar,offbar,armed,markers;
    uint32_t lastkey,keytime,keyup,settle,suspect,drift,mask,distance;
    int32_t error,prev;
    uint32_t flags,word,leg,stable,ink,window;
} AgvState;
uint32_t range_mm(uint32_t ticks);
void agv_step(AgvState *s,const AgvInput *in);
void agv_display(const AgvState *s, uint8_t *pixels);
#endif
