// trigger_logic.h - 대표화재램프(조도) + 주경종(전류) -> 카메라 기동 판정 로직
// 하드웨어 의존성 없음 (PC에서 g++ 단위테스트 가능). millis() 오버플로 안전(uint32_t 뺄셈).
#ifndef FIRE_TRIGGER_LOGIC_H
#define FIRE_TRIGGER_LOGIC_H

#include <stdint.h>

enum TriggerEvent : uint16_t {
  EV_NONE      = 0,
  EV_LAMP_ON   = 1 << 0,
  EV_LAMP_OFF  = 1 << 1,
  EV_CUR_ON    = 1 << 2,
  EV_CUR_OFF   = 1 << 3,
  EV_TRIG_ON   = 1 << 4,
  EV_TRIG_OFF  = 1 << 5,
  EV_CAM_ON    = 1 << 6,
  EV_CAM_OFF   = 1 << 7,
  EV_FAULT     = 1 << 8,   // 센서 고장 상태 변화
};

enum CamMode : uint8_t { CAM_AUTO = 0, CAM_FORCE_ON = 1, CAM_FORCE_OFF = 2 };

struct LogicConfig {
  float lux_abs_on;          // 램프 ON 절대 임계값 [lx]
  float lux_ratio_on;        // 램프 ON 상대 임계값 (baseline x ratio)
  float ma_on;               // 전류 ON 임계값 [mA]
  float ma_off;              // 전류 OFF 임계값 [mA] (히스테리시스)
  uint8_t on_count;          // 연속 N회 초과 시 ON 확정
  uint32_t lamp_off_hold_ms; // 이 시간 동안 계속 꺼져야 램프 OFF (점멸 대응)
  uint32_t cur_off_hold_ms;  // 이 시간 동안 계속 낮아야 전류 OFF
  uint32_t cam_hold_ms;      // 트리거 해제 후 카메라 유지
  uint8_t require_both;      // 1=AND(조도&전류), 0=OR
  uint8_t latch_lamp;        // 1=트리거 후 램프 켜져 있는 동안 유지 (주경종 정지해도 감시 지속)
  float baseline_alpha;      // 평상시 조도 EMA 계수
};

inline LogicConfig defaultLogicConfig() {
  LogicConfig c;
  c.lux_abs_on = 30.0f;
  c.lux_ratio_on = 3.0f;
  c.ma_on = 20.0f;
  c.ma_off = 10.0f;
  c.on_count = 3;
  c.lamp_off_hold_ms = 3000;
  c.cur_off_hold_ms = 2000;
  c.cam_hold_ms = 60000;
  c.require_both = 1;
  c.latch_lamp = 1;
  c.baseline_alpha = 0.02f;
  return c;
}

class TriggerLogic {
 public:
  TriggerLogic() : cfg_(defaultLogicConfig()) { reset(); }

  void begin(const LogicConfig& c) { cfg_ = c; reset(); }
  LogicConfig& config() { return cfg_; }

  void reset() {
    lamp_ = cur_ = trig_ = cam_ = false;
    lamp_cnt_ = cur_cnt_ = 0;
    lamp_low_since_ = cur_low_since_ = trig_off_at_ = 0;
    lamp_low_ = cur_low_ = false;
    baseline_ = -1.0f;
    fault_ = 0;
    cam_mode_ = CAM_AUTO;
  }

  void recalibrate() { baseline_ = -1.0f; }
  void setCamMode(CamMode m) { cam_mode_ = m; }
  CamMode camMode() const { return cam_mode_; }

  float lampThreshold() const {
    float rel = (baseline_ < 0.0f) ? 0.0f : baseline_ * cfg_.lux_ratio_on;
    return rel > cfg_.lux_abs_on ? rel : cfg_.lux_abs_on;
  }

  // lux_ok / ma_ok: 센서 읽기 성공 여부. manual: 시험 버튼/명령.
  // 반환: TriggerEvent 비트마스크
  uint16_t update(uint32_t now, float lux, bool lux_ok, float ma, bool ma_ok, bool manual) {
    uint16_t ev = EV_NONE;
    const bool p_lamp = lamp_, p_cur = cur_, p_trig = trig_, p_cam = cam_;
    const uint8_t p_fault = fault_;

    fault_ = (uint8_t)((lux_ok ? 0 : 1) | (ma_ok ? 0 : 2));

    // --- 조도(대표화재램프) ---
    if (lux_ok) {
      if (baseline_ < 0.0f) baseline_ = lux;
      const float th = lampThreshold();
      if (lux >= th) {
        lamp_low_ = false;
        if (!lamp_ && ++lamp_cnt_ >= cfg_.on_count) { lamp_ = true; lamp_cnt_ = 0; }
      } else {
        lamp_cnt_ = 0;
        if (!lamp_) {
          baseline_ += cfg_.baseline_alpha * (lux - baseline_);  // 평상시만 학습
        } else {
          if (!lamp_low_) { lamp_low_ = true; lamp_low_since_ = now; }
          if ((uint32_t)(now - lamp_low_since_) >= cfg_.lamp_off_hold_ms) { lamp_ = false; lamp_low_ = false; }
        }
      }
    }

    // --- 전류(주경종) ---
    if (ma_ok) {
      const float a = ma < 0 ? -ma : ma;
      if (a >= cfg_.ma_on) {
        cur_low_ = false;
        if (!cur_ && ++cur_cnt_ >= cfg_.on_count) { cur_ = true; cur_cnt_ = 0; }
      } else {
        cur_cnt_ = 0;
        if (cur_) {
          if (a < cfg_.ma_off) {
            if (!cur_low_) { cur_low_ = true; cur_low_since_ = now; }
            if ((uint32_t)(now - cur_low_since_) >= cfg_.cur_off_hold_ms) { cur_ = false; cur_low_ = false; }
          } else {
            cur_low_ = false;  // 히스테리시스 구간: 유지
          }
        }
      }
    }

    // --- 트리거 결합 (고장 센서는 판정에서 제외 = fail-safe) ---
    bool t;
    if (!lux_ok && !ma_ok) t = false;
    else if (!lux_ok) t = cur_;
    else if (!ma_ok) t = lamp_;
    else t = cfg_.require_both ? (lamp_ && cur_) : (lamp_ || cur_);
    if (!t && p_trig && cfg_.latch_lamp && lux_ok && lamp_) t = true;
    trig_ = t || manual;

    // --- 카메라 ---
    if (p_trig && !trig_) trig_off_at_ = now;
    bool cam_auto;
    if (trig_) cam_auto = true;
    else if (cam_) cam_auto = (uint32_t)(now - trig_off_at_) < cfg_.cam_hold_ms;
    else cam_auto = false;
    if (cam_mode_ == CAM_FORCE_ON) cam_ = true;
    else if (cam_mode_ == CAM_FORCE_OFF) cam_ = false;
    else cam_ = cam_auto;

    if (lamp_ != p_lamp) ev |= lamp_ ? EV_LAMP_ON : EV_LAMP_OFF;
    if (cur_ != p_cur) ev |= cur_ ? EV_CUR_ON : EV_CUR_OFF;
    if (trig_ != p_trig) ev |= trig_ ? EV_TRIG_ON : EV_TRIG_OFF;
    if (cam_ != p_cam) ev |= cam_ ? EV_CAM_ON : EV_CAM_OFF;
    if (fault_ != p_fault) ev |= EV_FAULT;
    return ev;
  }

  bool lamp() const { return lamp_; }
  bool current() const { return cur_; }
  bool trigger() const { return trig_; }
  bool camera() const { return cam_; }
  float baseline() const { return baseline_ < 0.0f ? 0.0f : baseline_; }
  uint8_t fault() const { return fault_; }

 private:
  LogicConfig cfg_;
  bool lamp_, cur_, trig_, cam_;
  uint8_t lamp_cnt_, cur_cnt_;
  bool lamp_low_, cur_low_;
  uint32_t lamp_low_since_, cur_low_since_, trig_off_at_;
  float baseline_;
  uint8_t fault_;
  CamMode cam_mode_;
};

#endif
