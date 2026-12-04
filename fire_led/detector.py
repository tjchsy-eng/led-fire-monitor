"""구역별 LED 점등 판정 + 오탐 방지(색상/밝기 임계값, 연속 프레임, 점멸 대응)."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional

import cv2
import numpy as np

from .profile import Profile, Thresholds, Zone

# HSV Hue 범위 (OpenCV: 0~180)
HUE_RANGES = {
    "red": [(0, 10), (170, 180)],
    "orange": [(8, 22)],
    "yellow": [(20, 35)],
    "green": [(40, 85)],
    "any": None,
}


def measure_roi(roi_bgr: np.ndarray, color: str, th: Thresholds,
                ref_bgr: Optional[np.ndarray] = None, gain: float = 1.0) -> float:
    """반환: 색상+밝기 조건을 만족하는 픽셀 비율.
    ref_bgr(평상시 기준 사진의 같은 영역)이 주어지면 기준 대비 밝아진 픽셀만 센다."""
    if roi_bgr.size == 0:
        return 0.0
    hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)
    v = hsv[..., 2]
    ranges = HUE_RANGES.get(color, HUE_RANGES["red"])
    if ranges is None:
        mask = v >= th.v_min
    else:
        h, s = hsv[..., 0], hsv[..., 1]
        hue_ok = np.zeros(h.shape, bool)
        for lo, hi in ranges:
            hue_ok |= (h >= lo) & (h <= hi)
        mask = hue_ok & (s >= th.s_min) & (v >= th.v_min)
        if color == "red":  # 중심이 하얗게 포화된 적색 LED 테두리 보완
            b, g, r = [roi_bgr[..., k].astype(np.int16) for k in range(3)]
            mask |= (r >= th.v_min * 0.8) & (r > g * 1.25) & (r > b * 1.25)
    if ref_bgr is not None and ref_bgr.shape == roi_bgr.shape:
        cur = roi_bgr.astype(np.float32)
        ref = ref_bgr.astype(np.float32) * gain
        dv = cur.max(axis=2) - ref.max(axis=2)
        dr = cur[..., 2] - ref[..., 2]
        mask = mask & ((dv >= th.min_v_delta) | (dr >= th.min_v_delta))
    return float(mask.mean())


def crop(img: np.ndarray, roi) -> np.ndarray:
    x, y, w, h = [int(v) for v in roi]
    H, W = img.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w), min(H, y + h)
    return img[y0:y1, x0:x1]


@dataclass
class ZoneState:
    zone: Zone
    history: Deque[bool]
    long_history: Deque[bool]
    baseline_ratio: float = 0.0
    active: bool = False
    frames_since_lit: int = 10 ** 9
    last_ratio: float = 0.0
    last_delta: float = 0.0
    on_time: Optional[float] = None
    blinking: bool = False

    def transitions(self) -> int:
        h = list(self.long_history)
        return sum(1 for a, b in zip(h, h[1:]) if a != b)


class LedZoneDetector:
    def __init__(self, profile: Profile):
        self.profile = profile
        self.th = profile.thresholds
        self.ref: Optional[np.ndarray] = None
        self.ref_mean = 0.0
        self.gain = 1.0
        self.states: Dict[str, ZoneState] = {
            z.id: ZoneState(zone=z, history=deque(maxlen=self.th.window),
                            long_history=deque(maxlen=max(self.th.off_hold_frames, self.th.window)))
            for z in profile.zones
        }

    def calibrate(self, normal_img: np.ndarray) -> None:
        """평상시(전 구역 소등) 기준 사진 등록"""
        self.ref = normal_img
        self.ref_mean = float(cv2.cvtColor(normal_img, cv2.COLOR_BGR2GRAY).mean())
        for st in self.states.values():
            st.baseline_ratio = measure_roi(crop(normal_img, st.zone.roi), st.zone.color, self.th)

    def is_lit(self, st: ZoneState, aligned: np.ndarray) -> bool:
        ref = crop(self.ref, st.zone.roi) if (self.ref is not None and self.th.use_reference_diff) else None
        ratio = measure_roi(crop(aligned, st.zone.roi), st.zone.color, self.th, ref, self.gain)
        st.last_ratio = ratio
        st.last_delta = ratio - (0.0 if ref is not None else st.baseline_ratio)
        return ratio >= self.th.min_ratio and st.last_delta >= self.th.min_ratio_delta

    def update(self, aligned: np.ndarray, ts: float) -> List[dict]:
        events = []
        if self.ref is not None and self.ref_mean > 0:  # 조명 변화 보정
            g = float(cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY).mean())
            self.gain = min(2.0, max(0.5, g / self.ref_mean))
        for st in self.states.values():
            lit = self.is_lit(st, aligned)
            st.history.append(lit)
            st.long_history.append(lit)
            st.frames_since_lit = 0 if lit else st.frames_since_lit + 1
            blink_now = st.transitions() >= self.th.blink_transitions
            if not st.active and sum(st.history) >= self.th.on_count:
                st.active = True
                st.on_time = ts
                st.blinking = blink_now
                events.append(self._event("FIRE_ON", st, ts))
            elif st.active and st.frames_since_lit >= self.th.off_hold_frames:
                st.active = False
                st.blinking = False
                events.append(self._event("FIRE_OFF", st, ts))
                st.on_time = None
            elif st.active and blink_now != st.blinking and st.frames_since_lit < self.th.window:
                st.blinking = blink_now  # 점등 <-> 점멸 표시 방식 변경
                events.append(self._event("FIRE_MODE", st, ts))
        return events

    def _event(self, etype: str, st: ZoneState, ts: float) -> dict:
        z = st.zone
        return {
            "type": etype,
            "zone_id": z.id,
            "zone_name": z.name,
            "location": z.location,
            "kind": z.kind,
            "mode": "점멸" if st.blinking else "점등",
            "ts": round(ts, 3),
            "ratio": round(st.last_ratio, 3),
            "delta": round(st.last_delta, 3),
        }

    def active_zones(self) -> List[Zone]:
        return [st.zone for st in self.states.values() if st.active]
