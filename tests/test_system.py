import os

import cv2
import numpy as np
import pytest

from fire_led import simulator as sim
from fire_led.align import Aligner
from fire_led.autosetup import build_profile, detect_led_rois
from fire_led.detector import LedZoneDetector
from fire_led.monitor import FireMonitor
from fire_led.notifier import MultiNotifier, format_event
from fire_led.profile import Profile, Zone
from fire_led.trigger import CameraController, CurrentSensorTrigger, ManualTrigger


@pytest.fixture(scope="module")
def prof(tmp_path_factory):
    d = tmp_path_factory.mktemp("prof")
    normal, lamp = sim.reference_images()
    return build_profile(str(d), normal, lamp, "SIM-16", "SIM", "SIM-16")


def test_autosetup_detects_all_leds(prof):
    assert len(prof.zones) == sim.N_ZONES
    # 행 우선 정렬 확인: Z01..Z08 같은 행, x 증가
    xs = [z.roi[0] for z in prof.zones[:8]]
    assert xs == sorted(xs)
    assert prof.zones[8].roi[1] > prof.zones[0].roi[1]


def test_profile_roundtrip(prof, tmp_path):
    prof.zones[0].location = "지하1층"
    p = prof.save(str(tmp_path / "profile.json"))
    p2 = Profile.load(p)
    assert p2.zones[0].location == "지하1층"
    assert p2.thresholds == prof.thresholds
    assert len(p2.zones) == len(prof.zones)


def _detector(prof):
    det = LedZoneDetector(prof)
    det.calibrate(cv2.imread(prof.reference_path))
    return det


def _frame(lit=(), glare=None):
    return sim.render(sim.draw_panel(lit, glare), sim.pose_matrix())


def test_single_frame_flash_ignored(prof):
    det = _detector(prof)
    evs = det.update(_frame({3}), 0)
    for i in range(1, 30):
        evs += det.update(_frame(), i)
    assert evs == []


def test_steady_on_detected(prof):
    det = _detector(prof)
    evs = []
    for i in range(10):
        evs += det.update(_frame({5}), i)
    assert [e["zone_id"] for e in evs if e["type"] == "FIRE_ON"] == ["Z06"]


def test_glare_ignored(prof):
    det = _detector(prof)
    c = sim.led_centers()[4]
    evs = []
    for i in range(30):
        evs += det.update(_frame(glare=c), i)
    assert evs == []


def test_blink_keeps_active_and_reports_mode(prof):
    det = _detector(prof)
    evs = []
    for i in range(120):
        lit = {7} if (i // 5) % 2 == 0 else set()
        evs += det.update(_frame(lit), i)
    types = [e["type"] for e in evs]
    assert types.count("FIRE_ON") == 1
    assert "FIRE_OFF" not in types
    assert any(e["type"] == "FIRE_MODE" and e["mode"] == "점멸" for e in evs)
    # 소등 후 off_hold_frames 지나면 복구
    for i in range(120, 120 + prof.thresholds.off_hold_frames + 2):
        evs += det.update(_frame(), i)
    assert evs[-1]["type"] == "FIRE_OFF"


def test_alignment_recovers_shifted_panel(prof):
    ref = cv2.imread(prof.reference_path)
    al = Aligner(ref, [z.roi for z in prof.zones])
    frame = sim.render(sim.draw_panel({2}), sim.pose_matrix(4, 40, -25, 0.93, 0.03))
    aligned, ok = al.align(frame)
    assert ok
    det = _detector(prof)
    evs = []
    for i in range(6):
        evs += det.update(aligned, i)
    assert [e["zone_id"] for e in evs] == ["Z03"]
    # 정렬 없이 판정하면 위치가 어긋나 검출 실패해야 함 (정렬 효과 확인)
    det2 = _detector(prof)
    raw = []
    for i in range(6):
        raw += det2.update(frame, i)
    assert "Z03" not in [e["zone_id"] for e in raw]


def test_camera_controller_trigger_and_hold(tmp_path):
    p = str(tmp_path / "v.avi")
    vw = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for _ in range(5):
        vw.write(np.zeros((48, 64, 3), np.uint8))
    vw.release()
    t = [0.0]
    trig = ManualTrigger()
    ctl = CameraController(p, trig, hold_seconds=10, clock=lambda: t[0])
    assert ctl.update() is False
    trig.set()
    assert ctl.update() is True and ctl.read() is not None
    trig.clear()
    t[0] = 5
    assert ctl.update() is True      # hold 중 유지
    t[0] = 11
    assert ctl.update() is False     # hold 경과 후 카메라 OFF
    with pytest.raises(NotImplementedError):
        CurrentSensorTrigger().is_active()


def test_format_event():
    ev = {"type": "FIRE_ON", "zone_name": "3구역", "location": "기계실", "mode": "점등", "ts": 1.0}
    assert "화재 발생" in format_event(ev) and "기계실" in format_event(ev)


def test_end_to_end_demo(tmp_path):
    from fire_led.__main__ import main
    assert main(["demo", "--out", str(tmp_path)]) == 0
    assert os.path.exists(tmp_path / "events.jsonl")
    assert len(os.listdir(tmp_path / "snapshots")) >= 4


def test_webserver_https(tmp_path, monkeypatch):
    import ssl
    import threading
    import urllib.request
    from fire_led import webserver
    monkeypatch.setattr(webserver, "CERT_DIR", str(tmp_path))
    srv, url = webserver.make_server(0, use_https=True, ip="127.0.0.1")
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        ctx = ssl._create_unverified_context()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
        body = opener.open(f"https://127.0.0.1:{port}/", timeout=5).read().decode("utf-8")
        assert "LED 화재구역 감시" in body
    finally:
        srv.shutdown()
        srv.server_close()


def test_dual_sensor_trigger_and_camera(tmp_path):
    from fire_led.trigger import DualSensorTrigger, SimulatedSensor
    p = str(tmp_path / "v.avi")
    vw = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for _ in range(5):
        vw.write(np.zeros((48, 64, 3), np.uint8))
    vw.release()
    lux, cur = SimulatedSensor("lux"), SimulatedSensor("current")
    t = [0.0]
    ctl = CameraController(p, DualSensorTrigger(lux, cur), hold_seconds=5, clock=lambda: t[0])
    lux.set()
    assert ctl.update() is False          # 조도만: OFF
    cur.set()
    assert ctl.update() is True           # 둘 다: ON
    lux.clear(); t[0] = 3
    assert ctl.update() is True           # 유지시간 내
    t[0] = 6
    assert ctl.update() is False          # 유지시간 경과: OFF


def test_reference_diff_ignores_already_bright_red(prof):
    # 평상시에도 밝은 적색인 영역(예: 붉은 스티커/표시등)은 기준사진 비교로 무시돼야 함
    normal = _frame({4})          # 5구역이 평상시부터 켜진 상태를 기준으로 촬영
    det = LedZoneDetector(prof)
    det.calibrate(normal)
    evs = []
    for i in range(10):
        evs += det.update(_frame({4, 2}), i)
    assert [e["zone_id"] for e in evs] == ["Z03"]


def test_reference_diff_lighting_change(prof):
    det = _detector(prof)
    evs = []
    for i in range(20):
        f = cv2.convertScaleAbs(_frame(), alpha=1.25, beta=0)   # 조명 25% 밝아짐
        evs += det.update(f, i)
    assert evs == []


def test_text_classify_and_baseline():
    from fire_led.text_detector import classify, norm
    base = [norm("P형 화재수신기 정상 감시중")]
    txt = "8형 화재수신기 정상 감시중\n화재 발생 2층 복도 감지기\n전원 이상"
    hits = classify(txt, base)
    assert [h["cat"] for h in hits] == ["fire", "trouble"]
    assert classify("설비 동작 B1 스프링클러 밸브")[0]["cat"] == "equip"


def test_text_detector_debounce():
    from fire_led.text_detector import TextRoi, TextZoneDetector
    seq = iter(["P형 화재수신기 정상"] + ["P형 화재수신기 정상\n화재 발생 3층"] * 3 + ["P형 화재수신기 정상"] * 3)
    det = TextZoneDetector([TextRoi("t1", "모니터", [0, 0, 20, 20])], ocr=lambda img: next(seq))
    img = np.zeros((40, 40, 3), np.uint8)
    det.calibrate(img)
    evs = []
    for i in range(6):
        evs += det.update(img, i)
    assert [e["type"] for e in evs] == ["FIRE_ON", "TEXT_OFF"]
    assert "3층" in evs[0]["message"]
