"""CLI: python -m fire_led <명령>"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import cv2


def _source(s: str):
    return int(s) if s.isdigit() else s


def _trigger(spec: str, log=None, failsafe=False):
    from .trigger import AlwaysOnTrigger, CurrentSensorTrigger, FileFlagTrigger
    if spec == "always":
        return AlwaysOnTrigger()
    if spec.startswith("file:"):
        return FileFlagTrigger(spec[5:])
    if spec == "current":
        return CurrentSensorTrigger()
    if spec.startswith("serial:"):  # serial:COM3[@115200] -> 아두이노(조도+전류) 연동
        from .serial_trigger import open_serial_trigger
        return open_serial_trigger(spec[7:], log_path=log, failsafe_active=failsafe)
    if spec.startswith("sensors:"):  # sensors:<폴더> -> 폴더/lux, 폴더/current 파일 둘 다 있으면 ON
        from .trigger import DualSensorTrigger, FileSensor
        d = spec[8:]
        return DualSensorTrigger(FileSensor(os.path.join(d, "lux")), FileSensor(os.path.join(d, "current")))
    raise SystemExit(f"알 수 없는 트리거: {spec}")


def cmd_simulate(a):
    from .simulator import generate_scenario
    paths = generate_scenario(a.out)
    for k, v in paths.items():
        print(f"{k}: {v}")


def cmd_autosetup(a):
    from .autosetup import build_profile
    normal, lamp = cv2.imread(a.normal), cv2.imread(a.lamp)
    if normal is None or lamp is None:
        raise SystemExit("이미지를 읽을 수 없습니다")
    prof = build_profile(a.profile_dir, normal, lamp, a.id or os.path.basename(a.profile_dir.rstrip("/\\")),
                         a.brand, a.model, a.color)
    print(f"{len(prof.zones)}개 LED 검출 -> {os.path.join(a.profile_dir, 'profile.json')}")
    print(f"미리보기: {os.path.join(a.profile_dir, 'zones_preview.png')} (구역명/위치는 profile.json 에서 수정)")


def cmd_setup(a):
    from .setup_gui import interactive_setup
    interactive_setup(a.profile_dir, a.image, a.id or os.path.basename(a.profile_dir.rstrip("/\\")),
                      a.brand, a.model, a.color, append=a.append)


def cmd_capture(a):
    cap = cv2.VideoCapture(_source(a.source))
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise SystemExit("캡처 실패")
    cv2.imwrite(a.out, frame)
    print(f"저장: {a.out}")


def cmd_run(a):
    from .monitor import FireMonitor, run
    from .notifier import ConsoleNotifier, JsonlNotifier, MultiNotifier, WebhookNotifier
    from .profile import Profile
    from .trigger import CameraController
    prof = Profile.load(a.profile)
    ns = [ConsoleNotifier()]
    if a.log:
        ns.append(JsonlNotifier(a.log))
    if a.webhook:
        ns.append(WebhookNotifier(a.webhook))
    mon = FireMonitor(prof, MultiNotifier(ns), snapshot_dir=a.snapshots)
    src = _source(a.source)
    trig = _trigger(a.trigger, log=a.arduino_log, failsafe=a.failsafe)
    serial_mode = a.trigger.startswith("serial:")
    if serial_mode:
        from .serial_trigger import ArduinoZoneNotifier
        mon.notifier = MultiNotifier(ns + [ArduinoZoneNotifier(trig.link)])
    ctl = CameraController(src, trig, hold_seconds=0 if serial_mode else a.hold, open_retry=serial_mode)  # serial: 유지시간은 아두이노 CAM_HOLD
    is_file = isinstance(src, str) and os.path.isfile(src)
    print(f"감시 시작: 프로필={prof.profile_id} ({prof.brand} {prof.model}), 구역 {len(prof.zones)}개, 소스={a.source}")
    evs = run(mon, ctl, is_file=is_file, max_frames=a.max_frames, display=a.display, out_video=a.out_video)
    trig.close()
    print(f"종료: 이벤트 {len(evs)}건, 정렬실패 프레임 {mon.align_fail}")


def cmd_arduino(a):
    from .serial_trigger import ArduinoLink, parse_spec
    port, baud = parse_spec(a.port)
    link = ArduinoLink(port, baud, log_path=a.log)
    link.send("PING")
    for c in a.cmd or []:
        link.send(c)
    print(f"아두이노 모니터: {a.port} (Ctrl+C 종료)")
    t0 = time.monotonic()
    shown = 0
    try:
        while a.seconds <= 0 or time.monotonic() - t0 < a.seconds:
            while shown < len(link.events):
                print(json.dumps(link.events[shown], ensure_ascii=False), flush=True)
                shown += 1
            if a.stat and link.state:
                st = link.state
                print(f"  lux={st.get('lux')} (기준 {st.get('base')}, 임계 {st.get('th')})  mA={st.get('ma')}  "
                      f"램프={st.get('lamp')} 전류={st.get('cur')} 트리거={st.get('trig')} 카메라={st.get('cam')}", flush=True)
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    link.close()
    return 0


def cmd_web(a):
    from .webserver import serve
    serve(a.port or (8000 if a.http else 8443), use_https=not a.http)


def cmd_demo(a):
    from .autosetup import build_profile
    from .monitor import FireMonitor, run
    from .notifier import ConsoleNotifier, JsonlNotifier, MultiNotifier
    from .profile import Profile
    from .simulator import EXPECTED, generate_scenario
    from .trigger import AlwaysOnTrigger, CameraController
    out = a.out
    paths = generate_scenario(os.path.join(out, "sample"))
    pdir = os.path.join(out, "profiles", "SIM-16")
    prof = build_profile(pdir, cv2.imread(paths["normal"]), cv2.imread(paths["lamp_test"]),
                         "SIM-16", "SIMULATOR", "SIM-16")
    locs = {"Z03": "지하1층 기계실", "Z11": "3층 복도"}
    for z in prof.zones:
        z.location = locs.get(z.id, "")
    prof.save()
    prof = Profile.load(pdir)
    print(f"[설정] LED {len(prof.zones)}개 자동 검출")
    mon = FireMonitor(prof, MultiNotifier([ConsoleNotifier(), JsonlNotifier(os.path.join(out, "events.jsonl"))]),
                      snapshot_dir=os.path.join(out, "snapshots"))
    ctl = CameraController(paths["video"], AlwaysOnTrigger(), hold_seconds=0)
    evs = run(mon, ctl, is_file=True, out_video=os.path.join(out, "annotated.avi"))
    on = {e["zone_id"] for e in evs if e["type"] == "FIRE_ON"}
    off = {e["zone_id"] for e in evs if e["type"] == "FIRE_OFF"}
    ok = len(prof.zones) == 16 and on == EXPECTED["on"] and off == EXPECTED["on"] and not (on & EXPECTED["never"])
    print(f"[결과] 화재감지={sorted(on)} 복구={sorted(off)} 정렬실패={mon.align_fail} -> {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def main(argv=None):
    p = argparse.ArgumentParser(prog="fire_led", description="P형 수신기 LED 화재구역 인식")
    sp = p.add_subparsers(dest="cmd", required=True)

    s = sp.add_parser("simulate", help="샘플 이미지/영상 생성")
    s.add_argument("--out", default="sample")
    s.set_defaults(fn=cmd_simulate)

    s = sp.add_parser("capture", help="카메라에서 한 장 캡처 (평상시/램프시험 사진용)")
    s.add_argument("--source", default="0")
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_capture)

    for name, fn, hlp in [("autosetup", cmd_autosetup, "램프시험 사진으로 LED 위치 자동 검출"),
                          ("setup", cmd_setup, "마우스로 LED 위치 직접 지정 (GUI)")]:
        s = sp.add_parser(name, help=hlp)
        s.add_argument("--profile-dir", required=True)
        s.add_argument("--id", default="")
        s.add_argument("--brand", default="")
        s.add_argument("--model", default="")
        s.add_argument("--color", default="red", choices=["red", "orange", "yellow", "green", "any"])
        if name == "autosetup":
            s.add_argument("--normal", required=True, help="평상시(전체 소등) 사진")
            s.add_argument("--lamp", required=True, help="램프시험(전체 점등) 사진")
        else:
            s.add_argument("--image", required=True, help="평상시 사진")
            s.add_argument("--append", action="store_true", help="기존 프로필에 구역 추가")
        s.set_defaults(fn=fn)

    s = sp.add_parser("run", help="감시 실행")
    s.add_argument("--profile", required=True, help="profile.json 또는 프로필 폴더")
    s.add_argument("--source", default="0", help="카메라 번호, 영상파일, RTSP 주소")
    s.add_argument("--trigger", default="always", help="always | serial:<포트>[@속도](아두이노 조도+전류) | file:<경로> | sensors:<폴더>(폴더/lux + 폴더/current 둘 다 있으면 ON) | current")
    s.add_argument("--arduino-log", default="arduino_events.jsonl", help="아두이노 이벤트 기록 (serial 트리거)")
    s.add_argument("--failsafe", action="store_true", help="아두이노 수신 끊기면 카메라 ON 유지")
    s.add_argument("--hold", type=float, default=60.0, help="트리거 해제 후 카메라 유지 시간(초)")
    s.add_argument("--display", action="store_true")
    s.add_argument("--out-video")
    s.add_argument("--snapshots", default="snapshots")
    s.add_argument("--log", default="events.jsonl")
    s.add_argument("--webhook")
    s.add_argument("--max-frames", type=int)
    s.set_defaults(fn=cmd_run)

    s = sp.add_parser("arduino", help="아두이노 시리얼 모니터/설정 (예: --cmd \"SET MA_ON 30\" --cmd SAVE)")
    s.add_argument("--port", required=True, help="COM3 / /dev/ttyACM0 [@115200]")
    s.add_argument("--cmd", action="append", help="보낼 명령 (여러 번 가능)")
    s.add_argument("--stat", action="store_true", help="1초마다 센서값 표시")
    s.add_argument("--seconds", type=float, default=0, help="0=무한")
    s.add_argument("--log")
    s.set_defaults(fn=cmd_arduino)

    s = sp.add_parser("web", help="폰용 웹 화면 서버 (같은 Wi-Fi, 기본 HTTPS -> 실시간 카메라)")
    s.add_argument("--port", type=int, default=0, help="기본 8443 (https) / 8000 (http)")
    s.add_argument("--http", action="store_true", help="HTTPS 끄기 (실시간 카메라 불가, 동영상 촬영만)")
    s.set_defaults(fn=cmd_web)

    s = sp.add_parser("demo", help="시뮬레이션 전체 검증 (생성->자동설정->감시)")
    s.add_argument("--out", default="demo_out")
    s.set_defaults(fn=cmd_demo)

    a = p.parse_args(argv)
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
