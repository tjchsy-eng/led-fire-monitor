"""램프시험(전체 LED 점등) 이미지와 평상시 이미지를 비교해 LED 위치(ROI) 자동 검출."""
from __future__ import annotations

import os
from typing import List, Optional

import cv2
import numpy as np

from .detector import HUE_RANGES
from .profile import Profile, Thresholds, Zone


def _color_mask(img: np.ndarray, color: str, s_min=80, v_min=150) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    ranges = HUE_RANGES.get(color, HUE_RANGES["red"])
    if ranges is None:
        m = v >= v_min
    else:
        hue_ok = np.zeros(h.shape, bool)
        for lo, hi in ranges:
            hue_ok |= (h >= lo) & (h <= hi)
        m = hue_ok & (s >= s_min) & (v >= v_min)
    return m.astype(np.uint8) * 255


def detect_led_rois(lamp_img: np.ndarray, normal_img: Optional[np.ndarray] = None,
                    color: str = "red", min_area: int = 15, max_area: int = 5000,
                    roi_scale: float = 1.6) -> List[List[int]]:
    """LED ROI 목록 [x,y,w,h] (행 우선 정렬)"""
    mask = _color_mask(lamp_img, color)
    if normal_img is not None:
        mask = cv2.bitwise_and(mask, cv2.bitwise_not(_color_mask(normal_img, color)))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k, iterations=2)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in contours:
        a = cv2.contourArea(c)
        if a < min_area or a > max_area:
            continue
        x, y, w, h = cv2.boundingRect(c)
        if max(w, h) > 3 * max(1, min(w, h)):  # 너무 길쭉한 것 제외
            continue
        cx, cy = x + w / 2, y + h / 2
        s = max(16, int(max(w, h) * roi_scale))
        boxes.append([int(cx - s / 2), int(cy - s / 2), s, s])
    if not boxes:
        return []
    # 행 정렬
    med_h = float(np.median([b[3] for b in boxes]))
    boxes.sort(key=lambda b: b[1])
    rows, cur = [], [boxes[0]]
    for b in boxes[1:]:
        if abs((b[1] + b[3] / 2) - (cur[-1][1] + cur[-1][3] / 2)) <= med_h:
            cur.append(b)
        else:
            rows.append(cur)
            cur = [b]
    rows.append(cur)
    out = []
    for r in rows:
        out.extend(sorted(r, key=lambda b: b[0]))
    return out


def build_profile(profile_dir: str, normal_img: np.ndarray, lamp_img: np.ndarray,
                  profile_id: str, brand: str = "", model: str = "", color: str = "red") -> Profile:
    rois = detect_led_rois(lamp_img, normal_img, color=color)
    os.makedirs(profile_dir, exist_ok=True)
    cv2.imwrite(os.path.join(profile_dir, "reference.png"), normal_img)
    cv2.imwrite(os.path.join(profile_dir, "lamp_test.png"), lamp_img)
    zones = [Zone(id=f"Z{i + 1:02d}", name=f"{i + 1}구역", roi=r, color=color) for i, r in enumerate(rois)]
    prof = Profile(profile_id=profile_id, brand=brand, model=model, zones=zones,
                   thresholds=Thresholds(), base_dir=profile_dir)
    prof.save()
    draw_zones(normal_img, zones, os.path.join(profile_dir, "zones_preview.png"))
    return prof


def draw_zones(img: np.ndarray, zones, path: Optional[str] = None) -> np.ndarray:
    vis = img.copy()
    for z in zones:
        x, y, w, h = z.roi
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 255, 255), 2)
        cv2.putText(vis, z.id, (x, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    if path:
        cv2.imwrite(path, vis)
    return vis
