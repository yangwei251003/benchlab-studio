// Only this trusted translation unit touches the board SDK. All new device
// drivers call B::* so production ELF bus transactions can also be replayed.
#include "bench.h"
#include "drivers.h"
#include "app.h"
#include <Arduino.h>
#ifdef BL_I2C
#include <Wire.h>
#endif
#if defined(BL_SPI) || defined(BL_SD)
#include <SPI.h>
#endif
#ifdef BL_SD
#include <SD.h>
#endif

struct Transaction {
  uint32_t op, a, b;
  const void *tx;
  uint32_t size;
  void *rx;
  uint32_t limit;
  const char *name;
};
static_assert(sizeof(Transaction)==32,"Requires 32-bit pointers");

#if defined(BL_USB) || defined(BL_UART)
template <typename S> static int serialOp(S &s, Transaction &r) {
  if (r.op==3) { s.begin(r.b); return 0; }
  if (r.op==5) return s.write(static_cast<const uint8_t*>(r.tx),r.size);
  unsigned i=0;
  while (i<r.limit && s.available()>0) {
    int v=s.read();
    if (v<0) break;
    static_cast<uint8_t*>(r.rx)[i++]=(uint8_t)v;
  }
  return (int)i;
}
#endif

extern "C" __attribute__((noinline,noclone,used)) int32_t bl_port(Transaction &r) {
  switch (r.op) {
#ifdef BL_I2C
    case 1: Wire.begin(); Wire.setClock(r.a); return 0;
    case 2: {
      if (r.size || !r.limit) {
        Wire.beginTransmission((uint8_t)r.a);
        bool ok=!r.size || Wire.write(static_cast<const uint8_t*>(r.tx),r.size)==r.size;
        if (Wire.endTransmission((uint8_t)(!r.limit || !ok))!=0 || !ok) return -1;
      }
      if (!r.limit) return 0;
      if (Wire.requestFrom((uint8_t)r.a,(uint8_t)r.limit)!=r.limit) return -1;
      for (unsigned i=0;i<r.limit;i++) {
        int c=Wire.read();
        if (c<0) return -1;
        static_cast<uint8_t*>(r.rx)[i]=(uint8_t)c;
      }
      return (int32_t)r.limit;
    }
#endif
    case 3: case 4: case 5:
#ifdef BL_USB
      if (r.a==0) return serialOp(Serial,r);
#endif
#ifdef BL_UART
      if (r.a==1) return serialOp(Serial1,r);
#endif
      return -1;
#ifdef BL_SPI
    case 6: SPI.begin(); return 0;
    case 7: {
      uint8_t pin=r.a & 255U;
      static const uint8_t modes[]={SPI_MODE0,SPI_MODE1,SPI_MODE2,SPI_MODE3};
      pinMode(pin,OUTPUT); digitalWrite(pin,HIGH);
      SPI.beginTransaction(SPISettings(r.b,MSBFIRST,modes[(r.a >> 8)&3]));
      digitalWrite(pin,LOW);
      for (unsigned i=0;i<r.size;i++) {
        uint8_t c=SPI.transfer(static_cast<const uint8_t*>(r.tx)[i]);
        if (r.rx) static_cast<uint8_t*>(r.rx)[i]=c;
      }
      digitalWrite(pin,HIGH); SPI.endTransaction();
      return r.limit;
    }
#endif
#ifdef BL_GPIO
    case 8: pinMode(r.a,r.b==1?OUTPUT:(r.b==2?INPUT_PULLUP:INPUT)); return 0;
    case 9: return digitalRead(r.a)==HIGH?1:0;
    case 10: digitalWrite(r.a,r.b?HIGH:LOW); return 0;
#endif
#ifdef BL_ADC
    case 11: return analogRead(r.a);
#endif
#ifdef BL_PWM
    case 12: analogWrite(r.a,r.b); return 0;
#endif
#ifdef BL_SD
    case 13: {
      if (r.a<=255) return SD.begin((uint8_t)r.a)?0:-1;
#ifdef SDCARD_SS_PIN
      return SD.begin(SDCARD_SS_PIN)?0:-1;
#else
      return -1;
#endif
    }
    case 14: {
      File f=SD.open(r.name,FILE_WRITE);
      if (!f) return -1;
      int32_t n=(int32_t)f.write(static_cast<const uint8_t*>(r.tx),r.size);
      f.flush();
      if (f.getWriteError()) n=-1;
      f.close();
      return n;
    }
    case 15: case 16: {
      File f=SD.open(r.name,FILE_READ);
      if (!f) return -1;
      int32_t n=(int32_t)f.size();
      if (r.op==15) n=f.seek(r.a)?f.read(r.rx,(uint16_t)r.limit):-1;
      f.close();
      return n;
    }
#endif
    default: return -1;
  }
}
// An indirect call keeps the ABI stable with whole-program optimization.
static int32_t (*volatile dispatch)(Transaction &)=bl_port;
namespace B {
  static int io(uint32_t op,uint32_t a=0,uint32_t b=0,const void *tx=nullptr,uint32_t size=0,
                void *rx=nullptr,uint32_t limit=0,const char *name=nullptr) {
    if ((size && !tx) || (limit && !rx) || size>2048 || limit>2048) return -1;
    Transaction r={op,a,b,tx,size,rx,limit,name};
    return dispatch(r);
  }
  bool wireBegin(uint32_t hz){ return hz>=10000 && hz<=400000 && !io(1,hz); }
  bool i2c(uint8_t a,const void *t,uint16_t s,void *r,uint16_t n) {
    return a>=8 && a<=119 && s<=32 && n<=32 && io(2,a,0,t,s,r,n)==n;
  }
  bool serialBegin(uint8_t p,uint32_t b){ return b>0 && !io(3,p,b); }
  int serialRead(uint8_t p,void *r,uint16_t n){ return io(4,p,0,nullptr,0,r,n); }
  int serialWrite(uint8_t p,const void *t,uint16_t n){ return io(5,p,0,t,n); }
  bool spiBegin(){ return !io(6); }
  bool transfer(uint8_t cs,uint32_t hz,uint8_t m,const void *t,void *r,uint16_t n){
    return m<=3 && hz && io(7,cs+256u*m,hz,t,n,r,r?n:0)==(r?n:0);
  }
  bool mode(uint8_t p,uint8_t d){ return d<3 && !io(8,p,d); }
  int read(uint8_t p){ return io(9,p); }
  bool write(uint8_t p,bool v){ return !io(10,p,v); }
  int adc(uint8_t p){ return io(11,p); }
  bool pwm(uint8_t p,uint8_t v){return !io(12,p,v);}
  bool sdMount(int cs){
#ifndef SDCARD_SS_PIN
    if (cs==-1) return false;
#endif
    return (cs==-1|| (cs>=0 && cs<=255)) && !io(13,(uint32_t)cs);
  }
  static bool valid(const char *s) {
    if (!s || !*s) return false;
    unsigned i=0,j=0; bool ext=false;
    for (;*s;s++) {
      char c=*s;
      if (c=='.' && i && !ext) {ext=true; continue;}
      if (!((c>='A' && c<='Z')||(c>='0' && c<='9')||c=='_'||c=='-')) return false;
      if ((ext && ++j>3)||(!ext && ++i>8)) return false;
    }
    return !ext || j;
  }
  int sdAppend(const char *p,const void *s,uint16_t n){return valid(p)?io(14,0,0,s,n,nullptr,0,p):-1;}
  int sdRead(const char *p,uint32_t off,void *r,uint16_t n){return valid(p)?io(15,off,0,nullptr,0,r,n,p):-1;}
  int32_t sdSize(const char *p){return valid(p)?io(16,0,0,nullptr,0,nullptr,0,p):-1;}
}

extern "C" __attribute__((noinline,noclone,used)) void bl_start(uint32_t now) { appBegin(now); }
extern "C" __attribute__((noinline,noclone,used)) void bl_tick(uint32_t now) { appTick(now); }
static uint32_t lastRun;
void setup() { lastRun=millis(); bl_start(lastRun); }
void loop() {
  uint32_t now=millis();
  if ((uint32_t)(now-lastRun)>=BL_PERIOD) {
    lastRun=now;
    bl_tick(now);
  }
}
