#pragma once
#include <string.h>
#include <stdint.h>
class MockEEPROM {
 public:
  uint8_t mem[1024];
  MockEEPROM() { memset(mem, 0xFF, sizeof mem); }
  template <typename T> void put(int a, const T& v) { memcpy(mem + a, &v, sizeof(T)); }
  template <typename T> void get(int a, T& v) { memcpy(&v, mem + a, sizeof(T)); }
};
extern MockEEPROM EEPROM;
