"""수신기 프로필(브랜드/모델별 레이아웃) 저장/로드."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from typing import List, Optional


@dataclass
class Zone:
    id: str
    name: str                 # 예: "1구역"
    roi: List[int]            # [x, y, w, h] (기준 이미지 좌표)
    color: str = "red"        # red | orange | yellow | green | any
    kind: str = "fire"        # fire | trouble | etc
    location: str = ""        # 예: "지하1층 기계실"


@dataclass
class Thresholds:
    s_min: int = 90           # HSV 채도 최소값 (반사광/백색광 배제)
    v_min: int = 150          # HSV 명도 최소값
    min_ratio: float = 0.10   # ROI 안에서 색상조건 만족 픽셀 비율
    min_ratio_delta: float = 0.08  # 평상시(소등) 대비 점등픽셀비율 증가량 (주변광 오탐 방지)
    window: int = 15          # 판정 윈도우(프레임)
    on_count: int = 4         # 윈도우 내 점등 프레임 수 >= on_count 이면 화재 확정
    off_hold_frames: int = 45 # 이 프레임 수 동안 계속 소등이면 복구 처리 (점멸 대응)
    use_reference_diff: bool = True  # 평상시 기준 사진 대비 밝아진 픽셀만 점등으로 판정
    min_v_delta: float = 40.0        # 기준 사진 대비 밝기 증가량
    blink_transitions: int = 3  # off_hold_frames 구간 내 on/off 전환 횟수 >= 이면 '점멸'


@dataclass
class AlignConfig:
    enabled: bool = True
    max_features: int = 2000
    min_inliers: int = 15
    ratio_test: float = 0.75
    realign_every: int = 1    # N 프레임마다 정렬 재계산


@dataclass
class Profile:
    profile_id: str
    brand: str = ""
    model: str = ""
    receiver_type: str = "P"
    reference_image: str = "reference.png"
    zones: List[Zone] = field(default_factory=list)
    thresholds: Thresholds = field(default_factory=Thresholds)
    align: AlignConfig = field(default_factory=AlignConfig)
    base_dir: str = field(default=".", repr=False)

    # ---------- 경로 ----------
    @property
    def reference_path(self) -> str:
        return os.path.join(self.base_dir, self.reference_image)

    # ---------- 직렬화 ----------
    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("base_dir", None)
        return d

    @classmethod
    def from_dict(cls, d: dict, base_dir: str = ".") -> "Profile":
        zones = [Zone(**z) for z in d.get("zones", [])]
        th = Thresholds(**d.get("thresholds", {}))
        al = AlignConfig(**d.get("align", {}))
        return cls(
            profile_id=d["profile_id"],
            brand=d.get("brand", ""),
            model=d.get("model", ""),
            receiver_type=d.get("receiver_type", "P"),
            reference_image=d.get("reference_image", "reference.png"),
            zones=zones,
            thresholds=th,
            align=al,
            base_dir=base_dir,
        )

    def save(self, path: Optional[str] = None) -> str:
        if path is None:
            path = os.path.join(self.base_dir, "profile.json")
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)
        return path

    @classmethod
    def load(cls, path: str) -> "Profile":
        if os.path.isdir(path):
            path = os.path.join(path, "profile.json")
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        return cls.from_dict(d, base_dir=os.path.dirname(os.path.abspath(path)))
