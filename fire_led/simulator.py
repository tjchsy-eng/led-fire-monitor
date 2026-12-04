"""카메라 없이 테스트하기 위한 P형 수신기 패널 이미지/영상 생성기."""
from __future__ import annotations

import math
import os
from typing import Dict, Iterable, List, Optional, Set, Tuple

import cv2
import numpy as np

PANEL_W, PANEL_H = 900, 560
CANVAS_W, CANVAS_H = 1280, 720
ROWS, COLS = 2, 8
N_ZONES = ROWS * COLS

OFF_RED = (40, 30, 110)
ON_RED = (50, 50, 255)


def led_centers() -> List[Tuple[int, int]]:
    """패널 좌표계에서 각 구역 화재 LED 중심"""
    pts = []
    x0, y0, dx, dy = 70, 150, 105, 150
    for r in range(ROWS):
        for c in range(COLS):
            pts.append((x0 + c * dx, y0 + r * dy))
    return pts


def draw_panel(lit: Iterable[int] = (), glare: Optional[Tuple[int, int]] = None) -> np.ndarray:
    lit = set(lit)
    p = np.full((PANEL_H, PANEL_W, 3), (196, 200, 202), np.uint8)
    cv2.rectangle(p, (0, 0), (PANEL_W - 1, PANEL_H - 1), (90, 90, 90), 6)
    cv2.rectangle(p, (6, 6), (PANEL_W - 7, 70), (110, 60, 30), -1)
    cv2.putText(p, "FIRE ALARM CONTROL PANEL", (24, 48), cv2.FONT_HERSHEY_DUPLEX, 1.1, (255, 255, 255), 2)
    cv2.putText(p, "P-TYPE  SIM-16", (640, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 230, 255), 2)
    for (sx, sy) in [(20, 90), (PANEL_W - 20, 90), (20, PANEL_H - 20), (PANEL_W - 20, PANEL_H - 20)]:
        cv2.circle(p, (sx, sy), 8, (120, 120, 120), -1)
        cv2.line(p, (sx - 5, sy), (sx + 5, sy), (60, 60, 60), 2)
    centers = led_centers()
    for i, (cx, cy) in enumerate(centers):
        cv2.rectangle(p, (cx - 45, cy - 55), (cx + 45, cy + 75), (150, 150, 150), 2)
        cv2.putText(p, f"ZONE {i + 1:02d}", (cx - 40, cy - 30), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (30, 30, 30), 1)
        cv2.putText(p, "FIRE", (cx - 15, cy + 28), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (40, 40, 40), 1)
        cv2.circle(p, (cx, cy + 50), 6, (40, 90, 100), -1)  # 단선 LED(소등)
        cv2.putText(p, "TRB", (cx + 10, cy + 55), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (40, 40, 40), 1)
        if i in lit:
            glow = np.zeros_like(p)
            cv2.circle(glow, (cx, cy), 16, ON_RED, -1)
            glow = cv2.GaussianBlur(glow, (0, 0), 5)
            p = cv2.add(p, glow // 2)
            cv2.circle(p, (cx, cy), 10, ON_RED, -1)
            cv2.circle(p, (cx, cy), 3, (200, 200, 255), -1)
        else:
            cv2.circle(p, (cx, cy), 10, OFF_RED, -1)
        cv2.circle(p, (cx, cy), 11, (70, 70, 70), 1)
    # 하단 조작부
    by = 470
    for j, name in enumerate(["RESET", "LAMP TEST", "BELL STOP", "SIREN STOP", "SWITCH"]):
        bx = 60 + j * 150
        cv2.rectangle(p, (bx, by), (bx + 120, by + 50), (80, 80, 80), -1)
        cv2.putText(p, name, (bx + 8, by + 32), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (240, 240, 240), 1)
    cv2.circle(p, (840, 495), 9, (60, 230, 60), -1)  # 전원 LED(녹색, 항상 점등)
    cv2.putText(p, "POWER", (812, 530), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (30, 30, 30), 1)
    cv2.putText(p, "SN 2026-1204-0001  AC220V", (560, 108), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (60, 60, 60), 1)
    if glare is not None:  # 백색 반사광
        ov = p.copy()
        cv2.ellipse(ov, glare, (45, 30), 20, 0, 360, (255, 255, 255), -1)
        ov = cv2.GaussianBlur(ov, (0, 0), 6)
        p = cv2.addWeighted(ov, 0.75, p, 0.25, 0)
    return p


def background() -> np.ndarray:
    g = np.linspace(70, 110, CANVAS_W, dtype=np.float32)
    bg = np.tile(g, (CANVAS_H, 1))
    return cv2.merge([bg, bg + 5, bg + 10]).clip(0, 255).astype(np.uint8)


def pose_matrix(angle_deg=0.0, tx=0.0, ty=0.0, scale=1.0, persp=0.0) -> np.ndarray:
    """패널 -> 캔버스 호모그래피"""
    cx, cy = CANVAS_W / 2 + tx, CANVAS_H / 2 + ty
    src = np.float32([[0, 0], [PANEL_W, 0], [PANEL_W, PANEL_H], [0, PANEL_H]])
    hw, hh = PANEL_W * scale / 2, PANEL_H * scale / 2
    dst = np.float32([[-hw, -hh * (1 - persp)], [hw, -hh * (1 + persp)], [hw, hh * (1 + persp)], [-hw, hh * (1 - persp)]])
    a = math.radians(angle_deg)
    R = np.float32([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    dst = dst @ R.T + np.float32([cx, cy])
    return cv2.getPerspectiveTransform(src, dst)


def render(panel: np.ndarray, M: np.ndarray, gain: float = 1.0, noise: float = 0.0,
           rng: Optional[np.random.Generator] = None) -> np.ndarray:
    bg = background()
    warped = cv2.warpPerspective(panel, M, (CANVAS_W, CANVAS_H))
    mask = cv2.warpPerspective(np.full(panel.shape[:2], 255, np.uint8), M, (CANVAS_W, CANVAS_H))
    out = bg.copy()
    out[mask > 0] = warped[mask > 0]
    if gain != 1.0 or noise > 0:
        f = out.astype(np.float32) * gain
        if noise > 0:
            rng = rng or np.random.default_rng(0)
            f += rng.normal(0, noise, f.shape)
        out = f.clip(0, 255).astype(np.uint8)
    return out


def reference_images() -> Tuple[np.ndarray, np.ndarray]:
    """(평상시 기준 이미지, 램프시험 이미지)"""
    M = pose_matrix()
    return render(draw_panel(), M), render(draw_panel(range(N_ZONES)), M)


def scenario_states(i: int) -> Tuple[Set[int], Optional[Tuple[int, int]]]:
    """프레임 i 의 (점등 구역 인덱스, 반사광 위치)"""
    lit: Set[int] = set()
    glare = None
    centers = led_centers()
    if 30 <= i < 60:                      # 반사광: 5구역 위 -> 오탐 없어야 함
        glare = centers[4]
    if i == 70:                           # 1프레임 순간 노이즈: 7구역 -> 오탐 없어야 함
        lit.add(6)
    if 90 <= i < 240:                     # 3구역 연속 점등
        lit.add(2)
    if 150 <= i < 240 and (i // 5) % 2 == 0:  # 11구역 점멸 (1.5Hz)
        lit.add(10)
    return lit, glare


SCENARIO_FRAMES = 320
SCENARIO_FPS = 15.0
EXPECTED = {
    "on": {"Z03", "Z11"},
    "never": {"Z05", "Z07"},
}


def frame_pose(i: int) -> np.ndarray:
    # 서서히 틀어짐 + 미세 흔들림
    drift = min(i / SCENARIO_FRAMES, 1.0)
    angle = 3.0 * drift + 0.4 * math.sin(i * 0.7)
    tx = 30 * drift + 2 * math.sin(i * 1.3)
    ty = -18 * drift + 2 * math.cos(i * 1.1)
    scale = 1.0 - 0.05 * drift
    persp = 0.03 * drift
    return pose_matrix(angle, tx, ty, scale, persp)


def generate_scenario(out_dir: str) -> Dict[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    rng = np.random.default_rng(42)
    normal, lamp = reference_images()
    paths = {
        "normal": os.path.join(out_dir, "normal.png"),
        "lamp_test": os.path.join(out_dir, "lamp_test.png"),
    }
    cv2.imwrite(paths["normal"], normal)
    cv2.imwrite(paths["lamp_test"], lamp)

    video = os.path.join(out_dir, "scenario.avi")
    vw = cv2.VideoWriter(video, cv2.VideoWriter_fourcc(*"MJPG"), SCENARIO_FPS, (CANVAS_W, CANVAS_H))
    if not vw.isOpened():
        raise RuntimeError("영상 저장 실패 (VideoWriter)")
    for i in range(SCENARIO_FRAMES):
        lit, glare = scenario_states(i)
        gain = 1.0 + 0.12 * math.sin(i * 0.05)
        frame = render(draw_panel(lit, glare), frame_pose(i), gain=gain, noise=4.0, rng=rng)
        vw.write(frame)
    vw.release()
    paths["video"] = video
    return paths
