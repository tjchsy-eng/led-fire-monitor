// 호스트(PC) 테스트용 최소 Arduino API 목(mock)
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <string>
#include <deque>

#define F(s) (s)
#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define A0 14
#define A1 15
#define PIN_LED 13u  // R4 코어처럼 매크로 정의 -> 이름 충돌 회귀 검사

extern uint32_t g_now;
extern int g_pin[32];
extern int g_pinMode[32];
inline uint32_t millis() { return g_now; }
inline void delay(uint32_t ms) { g_now += ms; }
inline void pinMode(uint8_t p, int m) { g_pinMode[p] = m; }
void digitalWrite(uint8_t p, int v);
inline int digitalRead(uint8_t p) { return g_pin[p]; }
inline int analogRead(uint8_t p) { return g_pin[p]; }

class MockSerial {
 public:
  std::deque<char> in;
  std::string out;
  void begin(long) {}
  int available() { return (int)in.size(); }
  int read() { if (in.empty()) return -1; char c = in.front(); in.pop_front(); return (unsigned char)c; }
  void feed(const std::string& s) { for (char c : s) in.push_back(c); in.push_back('\n'); }
  void print(const char* s) { out += s; }
  void print(char c) { out += c; }
  void print(long v) { out += std::to_string(v); }
  void print(int v) { out += std::to_string(v); }
  void print(unsigned long v) { out += std::to_string(v); }
  void print(bool v) { out += v ? "1" : "0"; }
  void print(double v, int d) { char b[48]; snprintf(b, sizeof b, "%.*f", d, v); out += b; }
  void println(char c) { out += c; out += "\n"; flush(); }
  void println(const char* s) { out += s; out += "\n"; flush(); }
  void flush() { size_t p; while ((p = out.find('\n')) != std::string::npos) { fwrite(out.data(), 1, p + 1, stdout); out.erase(0, p + 1); } }
};
extern MockSerial Serial;
