"""감시 루프: 트리거 -> 카메라 -> 정렬 -> LED 판정 -> 알림."""
from __future__ import annotations

import os
import time
from typing import List, Optional

import cv2
import numpy as np

from .align import Aligner
from .detector import LedZoneDetector
from .notifier import Notifier
from .profile import Profile
from .trigger import CameraController


class FireMonitor:
    def __init__(self, profile: Profile, notifier: Notifier, snapshot_dir: Optional[str] = None):
        self.profile = profile
        ref = cv2.imread(profile.reference_path)
        if ref is None:
            raise FileNotFoundError(f"기준 이미지 없음: {profile.reference_path}")
        self.ref = ref
        a = profile.align
        self.aligner = Aligner(ref, [z.roi for z in profile.zones], enabled=a.enabled,
                               max_features=a.max_features, min_inliers=a.min_inliers,
                               ratio_test=a.ratio_test, realign_every=a.realign_every)
        self.detector = LedZoneDetector(profile)
        self.detector.calibrate(ref)
        self.notifier = notifier
        self.snapshot_dir = snapshot_dir
        if snapshot_dir:
            os.makedirs(snapshot_dir, exist_ok=True)
        self.events: List[dict] = []
        self.align_fail = 0

    def process(self, frame: np.ndarray, ts: float) -> List[dict]:
        aligned, ok = self.aligner.align(frame)
        if not ok:
            self.align_fail += 1
        evs = self.detector.update(aligned, ts)
        for ev in evs:
            if self.snapshot_dir:
                fn = f"{ev['type']}_{ev['zone_id']}_{ev['ts']:.1f}s.jpg"
                path = os.path.join(self.snapshot_dir, fn)
                cv2.imwrite(path, self.annotate(frame, ok))
                ev["snapshot"] = path
            self.notifier.notify(ev)
            self.events.append(ev)
        return evs

    def annotate(self, frame: np.ndarray, align_ok: bool = True) -> np.ndarray:
        vis = frame.copy()
        for st in self.detector.states.values():
            poly = self.aligner.project_roi(st.zone.roi)
            col = (0, 0, 255) if st.active else (0, 200, 0)
            cv2.polylines(vis, [poly], True, col, 2)
            p = tuple(int(v) for v in poly[0][0])
            cv2.putText(vis, st.zone.id, (p[0], p[1] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1)
        act = [z.id for z in self.detector.active_zones()]
        status = f"ALIGN {'OK' if align_ok else 'FAIL'} ({self.aligner.last_inliers})  FIRE: {','.join(act) if act else '-'}"
        cv2.rectangle(vis, (0, 0), (vis.shape[1], 30), (0, 0, 0), -1)
        cv2.putText(vis, status, (8, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255) if act else (255, 255, 255), 2)
        return vis


def run(monitor: FireMonitor, controller: CameraController, is_file: bool = False,
        max_frames: Optional[int] = None, display: bool = False,
        out_video: Optional[str] = None, idle_sleep: float = 0.2) -> List[dict]:
    writer = None
    n = 0
    t0 = time.monotonic()
    try:
        while max_frames is None or n < max_frames:
            if not controller.update():
                time.sleep(idle_sleep)  # 대기 상태(카메라 OFF)
                continue
            frame = controller.read()
            if frame is None:
                if is_file:
                    break
                time.sleep(0.05)
                continue
            ts = n / controller.fps() if is_file else time.monotonic() - t0
            monitor.process(frame, ts)
            n += 1
            if display or out_video:
                vis = monitor.annotate(frame)
                if out_video:
                    if writer is None:
                        writer = cv2.VideoWriter(out_video, cv2.VideoWriter_fourcc(*"MJPG"),
                                                 controller.fps(), (vis.shape[1], vis.shape[0]))
                    writer.write(vis)
                if display:
                    cv2.imshow("Fire LED Monitor (q=quit)", vis)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
    finally:
        controller.release()
        if writer is not None:
            writer.release()
        if display:
            cv2.destroyAllWindows()
    return monitor.events
