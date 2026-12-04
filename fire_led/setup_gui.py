"""마우스로 LED 위치(ROI) 직접 지정 + 구역명 입력 (opencv-python GUI 버전 필요)."""
from __future__ import annotations

import os
from typing import Optional

import cv2

from .autosetup import draw_zones
from .profile import Profile, Zone


def interactive_setup(profile_dir: str, image_path: str, profile_id: str,
                      brand: str = "", model: str = "", color: str = "red",
                      append: bool = False) -> Profile:
    img = cv2.imread(image_path)
    if img is None:
        raise FileNotFoundError(image_path)
    pj = os.path.join(profile_dir, "profile.json")
    if append and os.path.exists(pj):
        prof = Profile.load(pj)
    else:
        os.makedirs(profile_dir, exist_ok=True)
        cv2.imwrite(os.path.join(profile_dir, "reference.png"), img)
        prof = Profile(profile_id=profile_id, brand=brand, model=model, base_dir=profile_dir)
    base = cv2.imread(prof.reference_path)
    vis = draw_zones(base, prof.zones)
    print("LED 영역을 드래그 후 SPACE/ENTER, 모두 끝나면 ESC")
    rois = cv2.selectROIs("ROI 설정 (ESC=완료)", vis, showCrosshair=True)
    cv2.destroyAllWindows()
    start = len(prof.zones)
    for k, r in enumerate(rois):
        x, y, w, h = [int(v) for v in r]
        if w == 0 or h == 0:
            continue
        idx = start + k + 1
        name = input(f"[{idx}] 구역명 (기본 {idx}구역): ").strip() or f"{idx}구역"
        loc = input(f"[{idx}] 설치 위치 (예: 지하1층 기계실, 생략 가능): ").strip()
        prof.zones.append(Zone(id=f"Z{idx:02d}", name=name, roi=[x, y, w, h], color=color, location=loc))
    prof.save()
    draw_zones(base, prof.zones, os.path.join(profile_dir, "zones_preview.png"))
    print(f"저장 완료: {pj} ({len(prof.zones)}개 구역)")
    return prof
