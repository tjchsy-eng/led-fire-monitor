// 펌웨어(.ino) 전체를 PC에서 실행하는 시뮬레이터.
// stdin 한 줄: "<t_ms> <lux> <mA> <btn 0/1> [bh 0/1] [ina 0/1]"  또는  "CMD <명령>"
// 각 시각까지 10ms 간격으로 loop() 실행. stdout = 아두이노 시리얼 출력, 릴레이 변화는 {"ev":"_RELAY"...} 로 출력.
#include "Arduino.h"
#include "Wire.h"
#include "EEPROM.h"
#include <iostream>
#include <sstream>

uint32_t g_now = 0;
int g_pin[32] = {0};
int g_pinMode[32] = {0};
float g_lux = 5, g_ma = 0, g_busv = 24.0f;
bool g_bh_present = true, g_ina_present = true;
MockSerial Serial;
MockWire Wire;
MockEEPROM EEPROM;
static int relayLast = -1;

void digitalWrite(uint8_t p, int v) {
  g_pin[p] = v;
  if (p == 7 && v != relayLast) {
    relayLast = v;
    printf("{\"ev\":\"_RELAY\",\"t\":%u,\"level\":%d}\n", g_now, v);
  }
}

#include "../fire_cam_trigger/fire_cam_trigger.ino"

int main() {
  g_pin[3] = HIGH;  // 버튼 풀업
  g_pin[2] = HIGH;
  g_pin[15] = 4;  // 클램프 영점 20mV
  setup();
  std::string line;
  while (std::getline(std::cin, line)) {
    if (line.empty() || line[0] == '#') continue;
    if (line.rfind("CMD ", 0) == 0) { Serial.feed(line.substr(4)); continue; }
    std::istringstream ss(line);
    unsigned long t; float lux, ma; int btn = 0, bh = 1, ina = 1;
    if (!(ss >> t >> lux >> ma)) continue;
    ss >> btn >> bh >> ina;
    while (g_now < t) { loop(); g_now += 10; }
    g_lux = lux; g_ma = ma; g_pin[3] = btn ? LOW : HIGH;
    {  // 클램프 센서(0~100mA -> 0~5V) 출력 + 영점 오프셋 20mV 시뮬레이션
      double v = 0.02 + ma / 100.0 * 5.0;
      if (v < 0) v = 0;
      if (v > 5) v = 5;
      g_pin[15] = (int)(v / 5.0 * 1023.0 + 0.5);
      g_pin[2] = ma > 20 ? LOW : HIGH;  // PC817 모드용
    }
    g_bh_present = bh; g_ina_present = ina;
  }
  loop();
  Serial.flush();
  return 0;
}
