// BenchLab | Portable low-voltage device boundary. No blocking reads.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>

namespace B {
  bool wireBegin(uint32_t hz=100000);
  bool i2c(uint8_t address, const void *tx, uint16_t txLen, void *rx, uint16_t rxLen);
  bool serialBegin(uint8_t port, uint32_t baud);
  int serialRead(uint8_t port, void *rx, uint16_t maxBytes);
  int serialWrite(uint8_t port, const void *tx, uint16_t bytes);
  bool spiBegin();
  bool transfer(uint8_t cs, uint32_t hz, uint8_t mode, const void *tx, void *rx, uint16_t bytes);
  bool mode(uint8_t pin,uint8_t direction); // 0=input, 1=output, 2=input with pull-up
  int read(uint8_t pin);
  bool write(uint8_t pin,bool level);
  int adc(uint8_t pin);
  bool pwm(uint8_t pin,uint8_t duty);
  bool sdMount(int cs=-1); // -1 uses the board's SDCARD_SS_PIN
  int sdAppend(const char *name,const void *tx,uint16_t bytes); // flush then close
  int sdRead(const char *name,uint32_t offset,void *rx,uint16_t maxBytes);
  int32_t sdSize(const char *name); // -1 missing or inaccessible
}
