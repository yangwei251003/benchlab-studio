#include "agv.h"
/* 10 ms cadence. Pitch is 8 mm. Sensor zero is on the vehicle's LEFT. */
static void fail(AgvState *s,uint32_t code) {
    s->stage=FAULT; s->fault=code;
    s->left=s->right=s->servo=s->ready=0;
}
static void enter(AgvState *s,uint32_t stage) {
    s->stage=stage; s->age=s->settle=s->suspect=s->drift=0;
    s->left=s->right=0; s->prev=s->error=0;
    s->onbar=s->offbar=s->armed=s->missing=0;
    s->word=s->ink=s->window=s->stable=0;
    if (stage==TO_PICK || stage==TO_DROP || stage==TO_HOME) s->leg=0;
}
static int clip(int x,int lo,int hi) { return x<lo?lo:x>hi?hi:x; }
uint32_t range_mm(uint32_t t) {
    /* Pololu 4071. A no-target pulse is different from a disconnected sensor. */
    if(t<930 || t>2130) return 0;
    if(t>=1850) return 2000;
    if(t<1001) return 1;
    return 2*(t-1000);
}
static uint32_t edge(AgvState *s, uint32_t down) {
    if(down!=s->lastkey){s->lastkey=down;s->keytime=0;}
    if(s->keytime<4) s->keytime++;
    if(s->keytime<4) return 0;
    if(!down) { s->keyup=1;return 0; }
    uint32_t e=s->keyup;s->keyup=0;return e;
}
static int measure(AgvState *s,const AgvInput *in) {
    int total=0,weighted=0;
    s->mask=0;
    for(int i=0;i<5;i++){
        int dark=clip((int)in->adc[i]-1100,0,2400);
        if (in->adc[i]>=DARK_LIMIT) s->mask|=1u<<i;
        total+=dark;
        weighted+=dark*(i-2)*100;
    }
    if(!s->mask || total<1100) return 0;
    s->error=weighted/total;
    return 1;
}

void agv_step(AgvState *s,const AgvInput *in) {
    uint32_t f=in->flags;
    uint32_t bottom=f&BOTTOM, top=f&TOP, loaded=f&CARGO;
    uint32_t pressed=edge(s,f&KEY);
    s->ms+=STEP_MS; s->distance=in->mm; s->flags=f;
    s->left=s->right=0;
    if(s->stage==FAULT) return; /* requires manual inspection and a physical reset */
    if(f&STOP){fail(s,F_ESTOP);return;}
    if(f&BAD_ADC){fail(s,F_ADC);return;}
    if(f&LATE){fail(s,F_TIME);return;}
    if(top&&bottom){fail(s,F_LIMIT);return;}
    /* Calibration can only be selected by holding KEY continuously from
       reset. No motor command and no automatic servo motion on entry. */
    if(s->stage==READY){
        if(s->ms==STEP_MS)s->leg=(f&KEY)!=0;
        if(!(f&KEY))s->leg=0;
    }
    if(!(f&RANGING)||!in->mm){
        s->ready=0; s->stable=0;
        if(s->stage!=READY || s->ms>600) fail(s,F_RANGE);
        return;
    }
    if(in->mm<MIN_MM) {s->blocked=1;s->clear=0;}
    if(s->blocked){
        if(in->mm>=CLEAR_MM) s->clear+=STEP_MS;
        else s->clear=0;
        if(s->clear>=HOLD_MS) s->blocked=0;
    }
    int visible=measure(s,in);
    if(s->stage==READY && s->leg && s->ms>=2200){
        enter(s,SERVICE);s->servo=s->ready=0;return;
    }
    if(s->stage==SERVICE){
        /* Detached horn only. Each fresh press gives at most 1.2 s. */
        if(pressed && !s->blocked && !loaded){
            s->servo=s->word==0?1500:s->word==1?SERVO_LOW:SERVO_HIGH;
            s->age=0;
        }
        if(s->servo){
            s->age+=STEP_MS;
            if(!(f&KEY)||s->age>1200||s->blocked||loaded){
                s->servo=0;
                s->word=(s->word+1)%3;
            }
        }
        return;
    }
    if(s->stage==READY||s->stage==DONE){
        s->servo=0;
        if(bottom && !top && !loaded && visible && !s->blocked && s->mask==31){
            if(s->stable<200) s->stable+=STEP_MS;
        }else s->stable=0;
        s->ready=s->stable>=200;
        if(pressed && s->ready){
            s->markers=0;s->stable=0;s->ready=0;s->pause=0;
            s->servo=SERVO_LOW; enter(s,TO_PICK);
        }
        return;
    }
    if(pressed) s->pause=!s->pause;
    if(s->pause||s->blocked) return;
    s->age+=STEP_MS;
    if(s->stage==LIFT||s->stage==LOWER) {
        int up=s->stage==LIFT;
        uint32_t hit=up?top:bottom;
        if(s->age>2600){fail(s,F_LIFT);return;}
        if((up && bottom && s->age>600)||(!up && top && s->age>600)){fail(s,F_SWITCH);return;}
        if(hit){
            s->settle+=STEP_MS;
            if(s->settle>=250){
                if(up && !loaded) {fail(s,F_LOAD);return;}
                if(!up && loaded) {fail(s,F_RELEASE);return;}
                enter(s,up?TO_DROP:TO_HOME);
            }
        }else{
            s->settle=0;
            if(up && s->servo<SERVO_HIGH) s->servo+=SERVO_STEP;
            if(!up && s->servo>SERVO_LOW) s->servo-=SERVO_STEP;
        }
        return;
    }
    uint32_t carrying=s->stage==TO_DROP;
    if((carrying&&!top)||(!carrying&&!bottom)){
        s->drift+=STEP_MS;
        if(s->drift>=40) fail(s,F_HOME);
        return;
    }
    s->drift=0;
    if((carrying&&!loaded)||(!carrying&&loaded)){
        s->suspect+=STEP_MS;
        if(s->suspect>=60) fail(s,F_LOST);
        return;
    }
    s->suspect=0;
    if(++s->leg>STATION_LIMIT){fail(s,F_TRAVEL);return;}
    if(!visible) {
        s->missing+=STEP_MS;
        if(s->missing>=WHITE_LIMIT) fail(s,F_LINE);
        return;
    }
    s->missing=0;
    /* A: left tab. B: right tab. H: left, then right.
       A plain full-width bar is never sufficient to command the lift. */
    unsigned wanted=carrying?2u:s->stage==TO_HOME?6u:1u;
    if((s->word||s->ink) && ++s->window>440) {fail(s,F_BAR);return;}
    unsigned tab=(s->mask&7u)==7u && !(s->mask&16u)?1u:
                 (s->mask&28u)==28u && !(s->mask&1u)?2u:0u;
    if(s->armed&&tab){
        if(!s->ink || (s->ink&3u)!=tab){s->ink=tab;s->stable=0;}
        if(s->stable<30){
            s->stable+=STEP_MS;
            if(s->stable==30){
                s->word=4*s->word+tab;
                if(s->word!=wanted && !(wanted==6&&s->word==1)){fail(s,F_CODE);return;}
            }
        }
        s->prev=s->error=0; s->left=s->right=400;
        return;
    }
    s->ink=s->stable=0;
    if(s->mask==31){
        s->onbar+=STEP_MS;
        s->offbar=0;
        if(s->onbar>1200){fail(s,F_STATION);return;}
        if(s->armed && s->onbar>=30){
            if(s->age<1600){fail(s,F_TRACK);return;}
            if(s->word!=wanted){fail(s,F_CODE);return;}
            s->markers++;
            if(s->stage==TO_PICK) enter(s,LIFT);
            else if(s->stage==TO_DROP) enter(s,LOWER);
            else { enter(s,DONE);s->servo=0; }
            return;
        }
    }else{
        s->onbar=0;
        s->offbar+=STEP_MS;
        if(s->offbar>=MARK_HOLD) s->armed=1;
    }
    int cruise=carrying?490:560;
    int e=s->error;
    int diff=e-s->prev;s->prev=e;
    int steering=clip((e*9)/4+diff*3,-355,355);
    if(s->mask==31) { cruise=400; steering=0; }
    if(e>95||e< -95) cruise=385;
    s->left=clip(cruise+steering,0,850);
    s->right=clip(cruise-steering,0,850);
}
