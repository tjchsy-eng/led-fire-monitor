#pragma once
#include <stdint.h>
// BH1750(0x23) + INA226(0x40) 레지스터 시뮬레이션
extern float g_lux, g_ma, g_busv;
extern bool g_bh_present, g_ina_present;

class MockWire {
  uint8_t addr_ = 0, buf_[8], n_ = 0, rd_[4], rn_ = 0, ri_ = 0, inaReg_ = 0;
 public:
  void begin() {}
  void beginTransmission(uint8_t a) { addr_ = a; n_ = 0; }
  void write(uint8_t v) { if (n_ < 8) buf_[n_++] = v; }
  uint8_t endTransmission() {
    bool ok = (addr_ == 0x23 && g_bh_present) || (addr_ == 0x40 && g_ina_present);
    if (!ok) return 2;
    if (addr_ == 0x40 && n_ >= 1) inaReg_ = buf_[0];
    return 0;
  }
  uint8_t requestFrom(uint8_t a, uint8_t q) {
    rn_ = ri_ = 0;
    uint16_t v = 0;
    if (a == 0x23 && g_bh_present) { double c = g_lux * 1.2; if (c > 65535) c = 65535; v = (uint16_t)(c + 0.5); }
    else if (a == 0x40 && g_ina_present) {
      if (inaReg_ == 0xFE) v = 0x5449;
      else if (inaReg_ == 0x01) v = (uint16_t)(int16_t)lround(g_ma / 1000.0 * 0.1 / 2.5e-6);
      else if (inaReg_ == 0x02) v = (uint16_t)lround(g_busv / 1.25e-3);
    } else return 0;
    rd_[0] = v >> 8; rd_[1] = v & 0xFF; rn_ = q < 2 ? q : 2;
    return rn_;
  }
  int read() { return ri_ < rn_ ? rd_[ri_++] : -1; }
};
extern MockWire Wire;
