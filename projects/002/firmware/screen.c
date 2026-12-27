#include "agv.h"
#include "bench.h"
/* Column patterns, least-significant pixel at the top. */
static const uint8_t glyphs[][5]={
    {62,65,65,65,62},{0,66,127,64,0},{98,81,73,73,70},{34,65,73,73,54},{24,20,18,127,16},
    {39,69,69,69,57},{62,73,73,73,48},{1,97,17,9,7},{54,73,73,73,54},{6,73,73,73,62},
    {126,9,9,9,126},{127,73,73,73,54},{62,65,65,65,34},{127,65,65,34,28},{127,73,73,73,65},
    {127,9,9,9,1},{62,65,73,73,122},{127,8,8,8,127},{65,65,127,65,65},{32,64,64,64,63},
    {127,8,20,34,65},{127,64,64,64,64},{127,2,12,2,127},{127,2,4,8,127},{62,65,65,65,62},
    {127,9,9,9,6},{62,65,81,33,94},{127,9,25,41,70},{38,73,73,73,50},{1,1,127,1,1},
    {63,64,64,64,63},{31,32,64,32,31},{63,64,56,64,63},{99,20,8,20,99},{3,4,120,4,3},{97,81,73,69,67}
};
static void txt(uint8_t *im,int x,int row,const char *v,unsigned big) {
    for(;*v&&x<124;v++){
        if(*v!=' '){
            int id=*v>='A'?*v-'A'+10:*v-'0';
            if(id<0||id>=36)continue;
            for(int col=0;col<5;col++){
                uint32_t b=glyphs[id][col];
                if(!big) im[row*128+x+col]=(uint8_t)b;
                else{
                    uint32_t m=0;
                    for(unsigned i=0;i<7;i++)if(b&(1u<<i))m|=3u<<(i*2);
                    for(int k=0;k<2;k++){
                        im[row*128+x+col*2+k]=m&255;
                        im[(row+1)*128+x+col*2+k]=m>>8;
                    }
                }
            }
        }
        x+=big?12:6;
    }
}
static void value(uint8_t *im,int x,int y,unsigned n) {
    char t[6]={0};int i=5;
    do{t[--i]='0'+n%10;n/=10;}while(n&&i);
    txt(im,x,y,t+i,0);
}
void agv_display(const AgvState *s,uint8_t *pix) {
    static const char *labels[]={"READY","PICK A","LIFT","DROP B","LOWER","HOME","DONE","FAULT","SERVO"};
    for(unsigned i=0;i<1024;i++) pix[i]=0;
    txt(pix,1,0,"BL 02",0);txt(pix,51,0,s->flags&CARGO?"LOAD":"FREE",0);
    txt(pix,93,0,"ST",0);value(pix,111,0,s->markers);
    for(int i=0;i<128;i++)pix[128+i]=2;
    txt(pix,2,2,s->fault?"FAULT":s->pause?"PAUSE":s->blocked?"BLOCK":labels[s->stage],1);
    if(s->fault){txt(pix,83,2,"E",0);value(pix,93,2,s->fault);}
    if(s->stage==READY)txt(pix,80,2,s->ready?"GO":"CHECK",0);
    if(s->stage==SERVICE){
        txt(pix,2,4,s->servo?"ON":"NEXT",0);
        value(pix,49,4,s->word==0?1500:s->word==1?SERVO_LOW:SERVO_HIGH);
        txt(pix,81,4,"US",0);txt(pix,2,6,"MOTOR OFF",0);return;
    }
    for(unsigned i=0;i<5;i++)for(unsigned j=0;j<10;j++)
        pix[128*4+i*14+j+1]=(s->mask&(1u<<i))?126u:(j==0||j==9?126u:66u);
    if(s->distance==2000)txt(pix,78,4,"CLEAR",0);
    else{value(pix,78,4,s->distance);txt(pix,108,4,"MM",0);}
    txt(pix,2,6,"L",0);value(pix,13,6,s->left/10);
    txt(pix,40,6,"R",0);value(pix,51,6,s->right/10);
    txt(pix,79,6,s->flags&TOP?"UP":s->flags&BOTTOM?"DOWN":"MOVING",0);
    for(int i=0;i<128;i++)pix[128*7+i]=i<(int)s->markers*42?0x38:0x10;
}
#define BSET REG(0x40010c10)
#define BREAD REG(0x40010c08)
#define SCL (1u<<6)
#define SDA (1u<<7)
static inline void wait_line(void){for(volatile int n=0;n<3;n++)__asm volatile("nop");}
static void drive(unsigned pin,int release){BSET=release?pin:pin<<16;wait_line();}
static int send(uint8_t value){
    for(int i=7;i>=0;i--){
        drive(SDA,value&(1<<i));drive(SCL,1);
        if(!(BREAD&SCL))return 0;
        drive(SCL,0);
    }
    drive(SDA,1);drive(SCL,1);
    int ack=(BREAD&(SDA|SCL))==SCL;
    drive(SCL,0);return ack;
}
static uint8_t address=0x3c;
static int transmit(unsigned mode,const uint8_t *data,unsigned n){
    if((BREAD&(SDA|SCL))!=(SDA|SCL))return 0;
    drive(SDA,0);drive(SCL,0);
    int ok=send(address<<1)&&send(mode);
    while(ok&&n--)ok=send(*data++);
    drive(SDA,0);drive(SCL,1);drive(SDA,1);
    return ok;
}
/* Slice OLED traffic to keep motor control independent of display refresh. */
uint32_t oled_tick(const AgvState *s,uint8_t *frame,uint32_t now){
    static int ready=0;
    static unsigned next,col;
    static const uint8_t init[]={0xae,0xd5,0x80,0xa8,63,0xd3,0,0x40,0x8d,0x14,
        0x20,0,0xa1,0xc8,0xda,0x12,0x81,0x7f,0xd9,0xf1,0xdb,0x40,0xa4,0xa6,0xaf};
    if(!ready){
        if((int32_t)(now-next)<0)return 0;
        ready=transmit(0,init,sizeof(init));
        if(!ready){address^=1;next=now+800;}
        col=0;
        return ready;
    }
    if(col==0){
        static const uint8_t window[]={0x21,0,127,0x22,0,7};
        agv_display(s,frame);
        ready=transmit(0,window,sizeof(window));
    }
    if(ready) ready=transmit(64,frame+col,16);
    if(!ready)next=now+800;
    col=(col+16)&1023u;
    return ready;
}
