"""기준 이미지 대비 패널 위치 보정 (ORB 특징점 + 호모그래피)."""
from __future__ import annotations

from typing import List, Optional, Sequence

import cv2
import numpy as np


class Aligner:
    def __init__(self, ref_img: np.ndarray, exclude_rois: Sequence[Sequence[int]] = (),
                 enabled: bool = True, max_features: int = 2000, min_inliers: int = 15,
                 ratio_test: float = 0.75, realign_every: int = 1):
        self.ref = ref_img
        self.h, self.w = ref_img.shape[:2]
        self.enabled = enabled
        self.min_inliers = min_inliers
        self.ratio_test = ratio_test
        self.realign_every = max(1, int(realign_every))
        self.H: Optional[np.ndarray] = None   # frame -> reference
        self.last_inliers = 0
        self._count = 0
        self.orb = cv2.ORB_create(nfeatures=max_features)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING)

        gray = cv2.cvtColor(ref_img, cv2.COLOR_BGR2GRAY)
        mask = np.full(gray.shape, 255, np.uint8)
        # LED 영역은 상태가 변하므로 특징점에서 제외
        for (x, y, w, h) in exclude_rois:
            pad = max(w, h) // 2
            cv2.rectangle(mask, (int(x - pad), int(y - pad)), (int(x + w + pad), int(y + h + pad)), 0, -1)
        self.kp_ref, self.des_ref = self.orb.detectAndCompute(gray, mask)

    @staticmethod
    def _valid(H: Optional[np.ndarray]) -> bool:
        if H is None or not np.all(np.isfinite(H)):
            return False
        det = float(np.linalg.det(H[:2, :2]))
        return 0.2 < det < 5.0

    def _estimate(self, frame: np.ndarray) -> bool:
        if self.des_ref is None or len(self.kp_ref) < self.min_inliers:
            return False
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        kp, des = self.orb.detectAndCompute(gray, None)
        if des is None or len(kp) < self.min_inliers:
            return False
        good = []
        for pair in self.matcher.knnMatch(des, self.des_ref, k=2):
            if len(pair) == 2 and pair[0].distance < self.ratio_test * pair[1].distance:
                good.append(pair[0])
        if len(good) < self.min_inliers:
            return False
        src = np.float32([kp[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
        dst = np.float32([self.kp_ref[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
        H, inl = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
        n = int(inl.sum()) if inl is not None else 0
        if n < self.min_inliers or not self._valid(H):
            return False
        self.H = H
        self.last_inliers = n
        return True

    def align(self, frame: np.ndarray):
        """반환: (기준좌표로 변환된 프레임, ok)"""
        if not self.enabled:
            if frame.shape[:2] != (self.h, self.w):
                frame = cv2.resize(frame, (self.w, self.h))
            return frame, True
        ok = True
        if self._count % self.realign_every == 0 or self.H is None:
            ok = self._estimate(frame)
        self._count += 1
        if self.H is None:
            return cv2.resize(frame, (self.w, self.h)), False
        warped = cv2.warpPerspective(frame, self.H, (self.w, self.h))
        return warped, ok

    def project_roi(self, roi: Sequence[int]) -> np.ndarray:
        """기준좌표 ROI -> 원본 프레임 좌표 다각형"""
        x, y, w, h = roi
        pts = np.float32([[x, y], [x + w, y], [x + w, y + h], [x, y + h]]).reshape(-1, 1, 2)
        if self.H is None or not self.enabled:
            return pts.astype(np.int32)
        Hinv = np.linalg.inv(self.H)
        return cv2.perspectiveTransform(pts, Hinv).astype(np.int32)
