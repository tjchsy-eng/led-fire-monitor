"""문자 표시형 수신기: 모니터 영역 OCR -> 화재/설비동작/고장 키워드 판정 (+기준 사진 문장 무시, 연속 확인)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Callable, Dict, List, Optional, Sequence

import cv2
import numpy as np

DEFAULT_KEYWORDS = {
    "fire": ["화재", "FIRE", "발화", "화재발생", "화재경보"],
    "equip": ["설비동작", "동작", "작동", "밸브", "펌프", "스프링클러", "프리액션", "준비작동",
              "가스방출", "방출", "배연", "제연", "방화셔터", "셔터"],
    "trouble": ["고장", "단선", "이상", "전원", "TROUBLE", "FAULT"],
}
_STRIP = re.compile(r"[\s|_~`'\".,:;·\-]+")


def norm(t: str) -> str:
    return _STRIP.sub("", (t or "").upper())


def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def classify(text: str, baseline: Sequence[str] = (), keywords: Optional[Dict[str, List[str]]] = None,
             sim: float = 0.8) -> List[dict]:
    """반환: [{cat, line}] (기준 사진에 있던 문장은 제외)"""
    kws = {k: [norm(w) for w in v if norm(w)] for k, v in (keywords or DEFAULT_KEYWORDS).items()}
    hits = []
    for line in (text or "").splitlines():
        line = line.strip()
        n = norm(line)
        if len(n) < 2 or any(similar(n, b) >= sim for b in baseline):
            continue
        for cat in ("fire", "equip", "trouble"):
            if any(k in n for k in kws.get(cat, [])):
                hits.append({"cat": cat, "line": line})
                break
    return hits


def preprocess(roi_bgr: np.ndarray, target_h: int = 96) -> np.ndarray:
    g = roi_bgr.max(axis=2) if roi_bgr.ndim == 3 else roi_bgr
    k = max(1.0, min(4.0, target_h / max(1, g.shape[0] / 2)))
    g = cv2.resize(g, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    if g.mean() < 128:  # 어두운 배경 + 밝은 글자 -> 반전
        g = 255 - g
    return g


def tesseract_ocr(img: np.ndarray) -> str:
    import pytesseract  # 선택 설치: pip install pytesseract + Tesseract(kor) 설치
    return pytesseract.image_to_string(img, lang="kor+eng", config="--psm 6")


@dataclass
class TextRoi:
    id: str
    name: str
    roi: List[int]                       # [x, y, w, h]
    baseline: List[str] = field(default_factory=list)


@dataclass
class _TState:
    hits: int = 0
    miss: int = 0
    active: bool = False
    cat: str = ""
    line: str = ""


class TextZoneDetector:
    def __init__(self, rois: List[TextRoi], ocr: Callable[[np.ndarray], str] = tesseract_ocr,
                 keywords: Optional[Dict[str, List[str]]] = None, confirm: int = 2):
        self.rois = rois
        self.ocr = ocr
        self.keywords = keywords
        self.confirm = confirm
        self.states: Dict[str, _TState] = {r.id: _TState() for r in rois}
        self.last_text: Dict[str, str] = {}

    @staticmethod
    def _crop(img, roi):
        x, y, w, h = [int(v) for v in roi]
        return img[max(0, y):y + h, max(0, x):x + w]

    def calibrate(self, normal_img: np.ndarray) -> None:
        for r in self.rois:
            t = self.ocr(preprocess(self._crop(normal_img, r.roi)))
            r.baseline = [norm(l) for l in t.splitlines() if len(norm(l)) >= 2]

    def update(self, img: np.ndarray, ts: float) -> List[dict]:
        events = []
        for r in self.rois:
            t = self.ocr(preprocess(self._crop(img, r.roi)))
            self.last_text[r.id] = t
            hits = classify(t, r.baseline, self.keywords)
            alarm = next((h for h in hits if h["cat"] == "fire"), None) or next((h for h in hits if h["cat"] == "equip"), None)
            st = self.states[r.id]
            if alarm:
                st.hits, st.miss = st.hits + 1, 0
            else:
                st.hits, st.miss = 0, st.miss + 1
            if alarm and not st.active and st.hits >= self.confirm:
                st.active, st.cat, st.line = True, alarm["cat"], alarm["line"]
                events.append(self._ev("FIRE_ON" if alarm["cat"] == "fire" else "EQUIP_ON", r, st, ts))
            elif not alarm and st.active and st.miss >= max(2, self.confirm + 1):
                st.active = False
                events.append(self._ev("TEXT_OFF", r, st, ts))
        return events

    @staticmethod
    def _ev(etype, r, st, ts):
        return {"type": etype, "zone_id": r.id, "zone_name": r.name, "location": st.line,
                "kind": st.cat, "mode": "문자", "ts": round(ts, 3), "message": st.line}
