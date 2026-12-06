// trigger_logic.h 단위테스트 (g++ -std=c++11)
#include <cstdio>
#include <cstdlib>
#include "../fire_cam_trigger/trigger_logic.h"

static int fails = 0, passes = 0;
#define CHECK(c) do { if (c) passes++; else { fails++; printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

struct Rig {
  TriggerLogic L; uint32_t t = 0; uint16_t acc = 0;
  Rig() { LogicConfig c = defaultLogicConfig(); c.cam_hold_ms = 5000; L.begin(c); }
  void run(uint32_t dur, float lux, float ma, bool lok = true, bool mok = true, bool man = false) {
    for (uint32_t k = 0; k < dur; k += 150, t += 150) acc |= L.update(t, lux, lok, ma, mok, man);
  }
};

int main() {
  { // 평상시: 아무것도 안 켜짐, baseline 학습
    Rig r; r.run(5000, 8, 0);
    CHECK(!r.L.lamp() && !r.L.current() && !r.L.trigger() && !r.L.camera());
    CHECK(r.L.baseline() > 7.5f && r.L.baseline() < 8.5f);
    CHECK(r.L.lampThreshold() >= 30.0f);
  }
  { // 램프만 -> AND 모드에서는 트리거 X
    Rig r; r.run(3000, 8, 0); r.run(3000, 200, 0);
    CHECK(r.L.lamp() && !r.L.trigger() && !r.L.camera());
  }
  { // 전류만 -> 트리거 X
    Rig r; r.run(3000, 8, 0); r.run(3000, 8, 80);
    CHECK(r.L.current() && !r.L.trigger());
  }
  { // 램프+전류 -> 트리거, 카메라 ON, 해제 후 hold 유지 후 OFF
    Rig r; r.run(3000, 8, 0); r.acc = 0; r.run(2000, 200, 80);
    CHECK(r.L.trigger() && r.L.camera());
    CHECK((r.acc & EV_TRIG_ON) && (r.acc & EV_CAM_ON) && (r.acc & EV_LAMP_ON) && (r.acc & EV_CUR_ON));
    r.run(4000, 200, 0);  // 주경종 정지, 램프 유지 -> latch 로 트리거 유지
    CHECK(r.L.trigger() && !r.L.current());
    r.run(4000, 8, 0);  // 램프 off-hold 3s, 전류 2s 지나 트리거 해제
    CHECK(!r.L.trigger() && r.L.camera());
    r.run(6000, 8, 0);
    CHECK(!r.L.camera());
  }
  { // latch 끄면 주경종 정지 시 트리거 해제
    Rig r; r.L.config().latch_lamp = 0; r.run(3000, 8, 0); r.run(2000, 200, 80); r.run(3000, 200, 0);
    CHECK(!r.L.trigger() && r.L.camera());
  }
  { // 단발 섬광(2샘플) 무시
    Rig r; r.run(3000, 8, 80); r.run(300, 500, 80); r.run(1000, 8, 80);
    CHECK(!r.L.lamp() && !r.L.trigger());
  }
  { // 점멸 램프(0.5s on/0.5s off) -> 계속 ON 유지
    Rig r; r.run(3000, 8, 80);
    for (int i = 0; i < 10; i++) { r.run(600, 200, 80); r.run(600, 8, 80); }
    CHECK(r.L.lamp() && r.L.trigger());
  }
  { // 주변광 전체 상승(형광등 켬): baseline 30 -> 임계 90, 60lx 는 오탐 X
    Rig r; r.run(20000, 30, 80);
    CHECK(r.L.lampThreshold() > 85.0f);
    r.run(3000, 60, 80);
    CHECK(!r.L.lamp());
  }
  { // 전류 히스테리시스 (15mA 는 ma_off~ma_on 사이 -> 유지)
    Rig r; r.run(1000, 8, 50); CHECK(r.L.current()); r.run(5000, 8, 15); CHECK(r.L.current());
    r.run(3000, 8, 5); CHECK(!r.L.current());
  }
  { // 음수 전류(역방향 배선)도 인식
    Rig r; r.run(1000, 8, -60); CHECK(r.L.current());
  }
  { // OR 모드
    Rig r; r.L.config().require_both = 0; r.run(2000, 8, 80); CHECK(r.L.trigger());
  }
  { // 조도센서 고장 -> 전류만으로 판정 (fail-safe) + FAULT 이벤트
    Rig r; r.run(1000, 8, 0); r.acc = 0; r.run(2000, 0, 80, false, true);
    CHECK(r.L.trigger() && (r.acc & EV_FAULT) && r.L.fault() == 1);
  }
  { // 둘 다 고장 -> 트리거 X, 시험버튼 -> 트리거
    Rig r; r.run(1000, 0, 0, false, false); CHECK(!r.L.trigger() && r.L.fault() == 3);
    r.run(300, 0, 0, false, false, true); CHECK(r.L.trigger() && r.L.camera());
  }
  { // 카메라 강제 ON/OFF
    Rig r; r.L.setCamMode(CAM_FORCE_ON); r.run(300, 8, 0); CHECK(r.L.camera());
    r.L.setCamMode(CAM_FORCE_OFF); r.run(2000, 200, 80); CHECK(r.L.trigger() && !r.L.camera());
    r.L.setCamMode(CAM_AUTO); r.run(300, 200, 80); CHECK(r.L.camera());
  }
  { // millis() 오버플로 구간 통과
    Rig r; r.t = 0xFFFFFFFFu - 3000; r.run(1000, 8, 0); r.run(2000, 200, 80);
    CHECK(r.L.trigger()); r.run(4000, 8, 0); CHECK(!r.L.trigger() && r.L.camera()); r.run(6000, 8, 0); CHECK(!r.L.camera());
  }
  printf("logic tests: %d passed, %d failed\n", passes, fails);
  return fails ? 1 : 0;
}
