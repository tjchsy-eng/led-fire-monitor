// fire_cam_trigger.ino  v1.1.0
// P형 수신기(비개조): 대표화재램프 조도(BH1750, 비접촉) + 주경종 선로 전류(분할형 DC 클램프 센서, 비접촉)
//  -> 카메라 전원 릴레이 ON + PC로 이벤트 전송
// 보드: Arduino UNO R3(호환) / UNO R4 Minima.  시리얼 115200, JSON Lines.
// 외부 라이브러리 없음 (Wire / EEPROM 만 사용).
//
// 핀맵
//   A4/SDA, A5/SCL : I2C (BH1750 0x23, INA226 0x40)
//   A1             : 분할형 DC 클램프 전류센서 출력 (10k 직렬 + 5.1V 제너 보호) - CURRENT_SENSOR 1 (기본)
//   A0             : (대안) LDR 분압 입력  - LAMP_SENSOR_BH1750 0
//   D2             : (대안) PC817 포토커플러 출력 - CURRENT_SENSOR 3
//   D3             : 시험 버튼 (GND 로, 내부 풀업)
//   D7             : 카메라 전원 릴레이 IN
//   D13            : 상태 LED (내장)
//
// 시리얼 명령 (줄 단위): PING | GET | CAM ON|OFF|AUTO | CAL | SET <KEY> <VAL> | SAVE | RESET | ZONE <id> <ON|OFF>
//   KEY: LUX_ABS, LUX_RATIO, MA_ON, MA_OFF, ON_COUNT, LAMP_HOLD(ms), CUR_HOLD(ms), CAM_HOLD(ms), MODE(1=AND,0=OR), LATCH(1/0)
//        CLAMP_FS(mA), CLAMP_V0(0mA 출력V), CLAMP_V1(FS 출력V), VREF(ADC 기준V), AUTOZERO(1/0)

#include <Arduino.h>
#include <Wire.h>
#include <EEPROM.h>
#include "trigger_logic.h"

#if defined(__AVR__)
#include <avr/wdt.h>
#endif

// ===== 센서 선택 (하나씩) =====
#ifndef LAMP_SENSOR_BH1750
#define LAMP_SENSOR_BH1750 1   // 0 이면 LDR(A0)
#endif
#define CUR_CLAMP 1    // 분할형 DC 클램프(플럭스게이트/홀) 아날로그 출력 - 선로 비절단, 수신기 비개조
#define CUR_INA226 2   // INA226 직렬 션트 (실험실 기준값 측정용)
#define CUR_OPTO 3     // PC817 전압 감지 (ON/OFF)
#ifndef CURRENT_SENSOR
#define CURRENT_SENSOR CUR_CLAMP
#endif

// ===== 하드웨어 설정 =====
#define FW_VERSION "1.1.0"
const uint8_t FC_PIN_LDR = A0;
const uint8_t FC_PIN_CLAMP = A1;
const uint8_t FC_PIN_OPTO = 2;
const uint8_t FC_PIN_TEST_BTN = 3;
const uint8_t FC_PIN_RELAY = 7;
const uint8_t FC_PIN_LED = 13;
const bool RELAY_ACTIVE_LOW = true;      // 일반 릴레이 모듈 = LOW 트리거
const uint8_t BH1750_ADDR = 0x23;        // ADDR 핀 GND
const uint8_t INA226_ADDR = 0x40;        // A0=A1=GND
const float SHUNT_OHM = 0.1f;            // 모듈 R100
const uint32_t SAMPLE_MS = 150;          // BH1750 H-res 변환 120ms 이상
const uint32_t STAT_MS = 1000;
const uint32_t EEPROM_MAGIC = 0x46434732UL; // "FCG2" (LogicConfig 구조 바뀌면 변경)
const uint32_t EEPROM_MAGIC_HW = 0x46434831UL; // "FCH1" (HwConfig)
const int EEPROM_HW_ADDR = 64;
const float ADC_MAX = 1023.0f;           // 10bit (UNO R3/Nano/R4 기본)

// 클램프 센서 환산: mA = (V - V0 - zeroTrim) / (V1 - V0) * FS
//  예) 0~100mA -> 0~5V : FS=100, V0=0, V1=5
//      4~20mA 출력 + 250Ω -> 1~5V : V0=1, V1=5  (V0 >= 0.5 이면 0.8×V0 미만 = 단선/전원 고장 검출)
struct HwConfig {
  float clamp_fs_ma;
  float clamp_v0;
  float clamp_v1;
  float vref;
  uint8_t auto_zero;
};
HwConfig hw = {100.0f, 0.0f, 5.0f, 5.0f, 1};
float zeroTrim = 0.0f;                   // 영점 자동추적 값 [V]
float lastClampV = 0.0f;

TriggerLogic logic;
bool bhOk = false, inaOk = false;
float lastLux = 0, lastMa = 0, lastBusV = 0;
bool luxOk = false, maOk = false;
uint32_t lastSample = 0, lastStat = 0;
uint8_t fireZones = 0;                   // PC가 알려준 화재 구역 수 (LED 표시용)
char rx[48];
uint8_t rxLen = 0;

// ---------------- 출력 ----------------
void kv(const char* k, float v, uint8_t d) { Serial.print(F(",\"")); Serial.print(k); Serial.print(F("\":")); Serial.print(v, d); }
void kvi(const char* k, long v) { Serial.print(F(",\"")); Serial.print(k); Serial.print(F("\":")); Serial.print(v); }

void emit(const char* ev) {
  Serial.print(F("{\"ev\":\"")); Serial.print(ev); Serial.print('"');
  kvi("t", (long)millis());
  kv("lux", lastLux, 1);
  kv("base", logic.baseline(), 1);
  kv("th", logic.lampThreshold(), 1);
  kv("ma", lastMa, 1);
  kv("v", lastBusV, 2);
  kvi("lamp", logic.lamp());
  kvi("cur", logic.current());
  kvi("trig", logic.trigger());
  kvi("cam", logic.camera());
  kvi("flt", logic.fault());
  Serial.println('}');
}

void emitCfg() {
  LogicConfig& c = logic.config();
  Serial.print(F("{\"ev\":\"CFG\""));
  kv("lux_abs", c.lux_abs_on, 1); kv("lux_ratio", c.lux_ratio_on, 2);
  kv("ma_on", c.ma_on, 1); kv("ma_off", c.ma_off, 1);
  kvi("on_count", c.on_count); kvi("lamp_hold", (long)c.lamp_off_hold_ms);
  kvi("cur_hold", (long)c.cur_off_hold_ms); kvi("cam_hold", (long)c.cam_hold_ms);
  kvi("mode", c.require_both); kvi("latch", c.latch_lamp); kvi("bh1750", bhOk); kvi("ina226", inaOk);
  kvi("cur_sensor", CURRENT_SENSOR); kv("clamp_fs", hw.clamp_fs_ma, 1); kv("clamp_v0", hw.clamp_v0, 3);
  kv("clamp_v1", hw.clamp_v1, 3); kv("vref", hw.vref, 3); kvi("autozero", hw.auto_zero); kv("zero", zeroTrim, 4);
  Serial.println('}');
}

void reply(const char* ev, const char* msg) {
  Serial.print(F("{\"ev\":\"")); Serial.print(ev); Serial.print(F("\",\"msg\":\"")); Serial.print(msg); Serial.println(F("\"}"));
}

// ---------------- I2C 센서 ----------------
bool i2cWrite8(uint8_t addr, uint8_t v) {
  Wire.beginTransmission(addr); Wire.write(v); return Wire.endTransmission() == 0;
}
bool i2cWriteReg16(uint8_t addr, uint8_t reg, uint16_t v) {
  Wire.beginTransmission(addr); Wire.write(reg); Wire.write((uint8_t)(v >> 8)); Wire.write((uint8_t)(v & 0xFF));
  return Wire.endTransmission() == 0;
}
bool i2cReadReg16(uint8_t addr, uint8_t reg, uint16_t& out) {
  Wire.beginTransmission(addr); Wire.write(reg);
  if (Wire.endTransmission() != 0) return false;
  if (Wire.requestFrom(addr, (uint8_t)2) != 2) return false;
  uint8_t hi = Wire.read(); uint8_t lo = Wire.read();
  out = ((uint16_t)hi << 8) | lo; return true;
}

bool bhBegin() {
  return i2cWrite8(BH1750_ADDR, 0x01) && i2cWrite8(BH1750_ADDR, 0x10);  // Power On, Continuous H-Res (1 lx, 120ms)
}
bool bhRead(float& lux) {
  if (Wire.requestFrom(BH1750_ADDR, (uint8_t)2) != 2) return false;
  uint16_t raw = ((uint16_t)Wire.read() << 8); raw |= Wire.read();
  lux = raw / 1.2f;  // 데이터시트: lx = count / 1.2 (MTreg 기본 69)
  return true;
}

bool inaBegin() {
  uint16_t id = 0;
  if (!i2cReadReg16(INA226_ADDR, 0xFE, id) || id != 0x5449) return false;  // Manufacturer ID "TI"
  return i2cWriteReg16(INA226_ADDR, 0x00, 0x4527);  // AVG16, VBUS/VSH 1.1ms, 연속 측정
}
bool inaRead(float& ma, float& busV) {
  uint16_t rs, rb;
  if (!i2cReadReg16(INA226_ADDR, 0x01, rs) || !i2cReadReg16(INA226_ADDR, 0x02, rb)) return false;
  const float shuntV = (int16_t)rs * 2.5e-6f;  // LSB 2.5uV
  ma = shuntV / SHUNT_OHM * 1000.0f;
  busV = rb * 1.25e-3f;                        // LSB 1.25mV
  return true;
}

// ---------------- 분할형 클램프 센서 ----------------
bool clampRead(float& ma) {
  uint32_t sum = 0;
  for (uint8_t i = 0; i < 16; i++) sum += (uint32_t)analogRead(FC_PIN_CLAMP);
  const float v = (sum / 16.0f) / ADC_MAX * hw.vref;
  lastClampV = v;
  const float span = hw.clamp_v1 - hw.clamp_v0;
  if (span <= 0.001f) return false;
  if (hw.clamp_v0 >= 0.5f && v < hw.clamp_v0 * 0.8f) { ma = 0; return false; }  // live-zero 상실 = 단선/센서 전원 이상
  ma = (v - hw.clamp_v0 - zeroTrim) / span * hw.clamp_fs_ma;
  // 영점 자동추적: 전류 OFF 상태이고 값이 작을 때만 (온도 드리프트 보정, 최대 ±5% FS)
  if (hw.auto_zero && !logic.current()) {
    const float a = ma < 0 ? -ma : ma;
    if (a < logic.config().ma_off * 0.5f) {
      zeroTrim += 0.02f * (v - hw.clamp_v0 - zeroTrim);
      const float lim = span * 0.05f;
      if (zeroTrim > lim) zeroTrim = lim;
      if (zeroTrim < -lim) zeroTrim = -lim;
    }
  }
  return true;
}

// ---------------- 센서 읽기 ----------------
void readSensors() {
#if LAMP_SENSOR_BH1750
  if (!bhOk) bhOk = bhBegin();
  luxOk = bhOk && bhRead(lastLux);
  if (!luxOk) bhOk = false;
#else
  lastLux = analogRead(FC_PIN_LDR);  // LDR: 밝을수록 값 증가하도록 배선(LDR 상단, 10k 하단). 단위=ADC count
  luxOk = true;
#endif
#if CURRENT_SENSOR == CUR_CLAMP
  maOk = clampRead(lastMa);
  lastBusV = lastClampV;  // 이벤트의 "v" = 센서 출력 전압
#elif CURRENT_SENSOR == CUR_INA226
  if (!inaOk) inaOk = inaBegin();
  maOk = inaOk && inaRead(lastMa, lastBusV);
  if (!maOk) inaOk = false;
#else
  const bool on = digitalRead(FC_PIN_OPTO) == LOW;  // 포토커플러 ON = 주경종 전압 인가
  lastMa = on ? 100.0f : 0.0f;
  lastBusV = on ? 24.0f : 0.0f;
  maOk = true;
#endif
}

// ---------------- 설정 저장 ----------------
void saveCfg() {
  EEPROM.put(0, EEPROM_MAGIC);
  EEPROM.put(4, logic.config());
  EEPROM.put(EEPROM_HW_ADDR, EEPROM_MAGIC_HW);
  EEPROM.put(EEPROM_HW_ADDR + 4, hw);
}
void loadCfg() {
  uint32_t m = 0;
  EEPROM.get(0, m);
  if (m == EEPROM_MAGIC) {
    LogicConfig c;
    EEPROM.get(4, c);
    if (c.on_count > 0 && c.lux_ratio_on > 0 && c.ma_on > 0) logic.begin(c);
  }
  EEPROM.get(EEPROM_HW_ADDR, m);
  if (m == EEPROM_MAGIC_HW) {
    HwConfig h;
    EEPROM.get(EEPROM_HW_ADDR + 4, h);
    if (h.clamp_fs_ma > 0 && h.clamp_v1 > h.clamp_v0 && h.vref > 1.0f) hw = h;
  }
}

// ---------------- 명령 처리 ----------------
bool setKey(const char* k, float v) {
  LogicConfig& c = logic.config();
  if (!strcmp(k, "LUX_ABS")) c.lux_abs_on = v;
  else if (!strcmp(k, "LUX_RATIO")) c.lux_ratio_on = v;
  else if (!strcmp(k, "MA_ON")) c.ma_on = v;
  else if (!strcmp(k, "MA_OFF")) c.ma_off = v;
  else if (!strcmp(k, "ON_COUNT")) c.on_count = (uint8_t)(v < 1 ? 1 : v);
  else if (!strcmp(k, "LAMP_HOLD")) c.lamp_off_hold_ms = (uint32_t)v;
  else if (!strcmp(k, "CUR_HOLD")) c.cur_off_hold_ms = (uint32_t)v;
  else if (!strcmp(k, "CAM_HOLD")) c.cam_hold_ms = (uint32_t)v;
  else if (!strcmp(k, "MODE")) c.require_both = v != 0 ? 1 : 0;
  else if (!strcmp(k, "LATCH")) c.latch_lamp = v != 0 ? 1 : 0;
  else if (!strcmp(k, "CLAMP_FS")) { if (v <= 0) return false; hw.clamp_fs_ma = v; }
  else if (!strcmp(k, "CLAMP_V0")) hw.clamp_v0 = v;
  else if (!strcmp(k, "CLAMP_V1")) hw.clamp_v1 = v;
  else if (!strcmp(k, "VREF")) { if (v < 1.0f) return false; hw.vref = v; }
  else if (!strcmp(k, "AUTOZERO")) { hw.auto_zero = v != 0 ? 1 : 0; if (!hw.auto_zero) zeroTrim = 0; }
  else return false;
  return true;
}

void handleCommand(char* line) {
  for (char* p = line; *p; ++p) if (*p >= 'a' && *p <= 'z') *p -= 32;  // 대문자화
  char* cmd = strtok(line, " ");
  if (!cmd) return;
  char* a1 = strtok(NULL, " ");
  char* a2 = strtok(NULL, " ");
  if (!strcmp(cmd, "PING")) reply("PONG", FW_VERSION);
  else if (!strcmp(cmd, "GET")) emitCfg();
  else if (!strcmp(cmd, "CAL")) { logic.recalibrate(); zeroTrim = lastClampV - hw.clamp_v0; reply("OK", "CAL"); }  // 주경종 정지 상태에서 실행
  else if (!strcmp(cmd, "SAVE")) { saveCfg(); reply("OK", "SAVE"); }
  else if (!strcmp(cmd, "RESET")) {
    logic.begin(defaultLogicConfig());
    hw.clamp_fs_ma = 100.0f; hw.clamp_v0 = 0.0f; hw.clamp_v1 = 5.0f; hw.vref = 5.0f; hw.auto_zero = 1; zeroTrim = 0;
    saveCfg(); reply("OK", "RESET");
  }
  else if (!strcmp(cmd, "CAM") && a1) {
    if (!strcmp(a1, "ON")) logic.setCamMode(CAM_FORCE_ON);
    else if (!strcmp(a1, "OFF")) logic.setCamMode(CAM_FORCE_OFF);
    else logic.setCamMode(CAM_AUTO);
    reply("OK", a1);
  }
  else if (!strcmp(cmd, "SET") && a1 && a2) {
    if (setKey(a1, (float)atof(a2))) emitCfg(); else reply("ERR", "KEY");
  }
  else if (!strcmp(cmd, "ZONE") && a1 && a2) {
    if (!strcmp(a2, "ON")) { if (fireZones < 255) fireZones++; }
    else if (fireZones > 0) fireZones--;
    reply("OK", "ZONE");
  }
  else reply("ERR", "CMD");
}

void pollSerial() {
  while (Serial.available() > 0) {
    const char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (rxLen > 0) { rx[rxLen] = '\0'; handleCommand(rx); rxLen = 0; }
    } else if (rxLen < sizeof(rx) - 1) {
      rx[rxLen++] = ch;
    }
  }
}

// ---------------- 출력 장치 ----------------
void applyOutputs() {
  const bool on = logic.camera();
  digitalWrite(FC_PIN_RELAY, (on != RELAY_ACTIVE_LOW) ? HIGH : LOW);
  // LED: 화재구역 수신 -> 빠른 점멸, 트리거 -> 점등, 대기 -> 2초마다 짧게
  const uint32_t t = millis();
  bool led;
  if (fireZones > 0) led = (t / 125) % 2;
  else if (logic.trigger()) led = true;
  else led = (t % 2000) < 50;
  digitalWrite(FC_PIN_LED, led ? HIGH : LOW);
}

void setup() {
  digitalWrite(FC_PIN_RELAY, RELAY_ACTIVE_LOW ? HIGH : LOW);  // 부팅 시 카메라 OFF
  pinMode(FC_PIN_RELAY, OUTPUT);
  pinMode(FC_PIN_LED, OUTPUT);
  pinMode(FC_PIN_TEST_BTN, INPUT_PULLUP);
  pinMode(FC_PIN_OPTO, INPUT_PULLUP);
  Serial.begin(115200);
  Wire.begin();
#if defined(WIRE_HAS_TIMEOUT)
  Wire.setWireTimeout(25000, true);  // I2C 버스 hang 방지
#endif
  logic.begin(defaultLogicConfig());
  loadCfg();
#if LAMP_SENSOR_BH1750
  bhOk = bhBegin();
#endif
#if CURRENT_SENSOR == CUR_INA226
  inaOk = inaBegin();
#endif
  Serial.print(F("{\"ev\":\"BOOT\",\"fw\":\"" FW_VERSION "\""));
  kvi("bh1750", bhOk); kvi("ina226", inaOk); kvi("cur_sensor", CURRENT_SENSOR);
  Serial.println('}');
  emitCfg();
#if defined(__AVR__)
  wdt_enable(WDTO_2S);
#endif
}

void loop() {
#if defined(__AVR__)
  wdt_reset();
#endif
  pollSerial();
  const uint32_t now = millis();
  if ((uint32_t)(now - lastSample) >= SAMPLE_MS) {
    lastSample = now;
    readSensors();
    const bool manual = digitalRead(FC_PIN_TEST_BTN) == LOW;
    const uint16_t ev = logic.update(now, lastLux, luxOk, lastMa, maOk, manual);
    if (ev & EV_FAULT) emit("FAULT");
    if (ev & EV_LAMP_ON) emit("LAMP_ON");
    if (ev & EV_LAMP_OFF) emit("LAMP_OFF");
    if (ev & EV_CUR_ON) emit("CUR_ON");
    if (ev & EV_CUR_OFF) emit("CUR_OFF");
    if (ev & EV_TRIG_ON) emit("TRIG_ON");
    if (ev & EV_TRIG_OFF) emit("TRIG_OFF");
    if (ev & EV_CAM_ON) emit("CAM_ON");
    if (ev & EV_CAM_OFF) { emit("CAM_OFF"); fireZones = 0; }
  }
  if ((uint32_t)(now - lastStat) >= STAT_MS) { lastStat = now; emit("STAT"); }
  applyOutputs();
}
