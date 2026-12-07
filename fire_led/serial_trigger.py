"""아두이노(fire_cam_trigger.ino) 시리얼 연동.

아두이노 -> PC : JSON Lines  {"ev":"TRIG_ON","lux":..,"ma":..,"lamp":1,"cur":1,"trig":1,"cam":1,...}
PC -> 아두이노 : PING | GET | CAM ON|OFF|AUTO | CAL | SET <KEY> <VAL> | SAVE | ZONE <id> <ON|OFF>

사용:  python -m fire_led run --profile ... --trigger serial:COM3          (Windows)
       python -m fire_led run --profile ... --trigger serial:/dev/ttyACM0  (Linux)
       --trigger serial:COM3@115200 (속도 지정), serial:loop:// (테스트)
"""
from __future__ import annotations

import json
import threading
import time
from typing import Callable, Dict, List, Optional

from .notifier import Notifier
from .trigger import TriggerSource

STATE_KEYS = ("lux", "base", "th", "ma", "v", "lamp", "cur", "trig", "cam", "flt")


def parse_line(line) -> Optional[dict]:
    """시리얼 한 줄 -> dict (JSON 이 아니거나 ev 없으면 None)"""
    if isinstance(line, (bytes, bytearray)):
        line = line.decode("utf-8", errors="replace")
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        d = json.loads(line)
    except ValueError:
        return None
    if not isinstance(d, dict) or "ev" not in d:
        return None
    return d


def parse_spec(spec: str):
    """'COM3@115200' -> ('COM3', 115200)"""
    port, _, baud = spec.partition("@")
    return port, int(baud) if baud else 115200


class ArduinoLink:
    """시리얼 수신 스레드 + 최신 상태 보관.

    ser: pyserial 호환 객체(readline/write/close). None 이면 port 로 연다.
    """

    def __init__(self, port: str = "", baud: int = 115200, ser=None,
                 on_event: Optional[Callable[[dict], None]] = None, log_path: Optional[str] = None):
        if ser is None:
            import serial  # pyserial
            ser = serial.serial_for_url(port, baudrate=baud, timeout=0.2)
        self.ser = ser
        self.on_event = on_event
        self.log_path = log_path
        self.state: Dict[str, float] = {}
        self.last_seen: Optional[float] = None
        self.events: List[dict] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._th = threading.Thread(target=self._loop, name="arduino-rx", daemon=True)
        self._th.start()

    # ---- 수신 ----
    def handle(self, d: dict, now: Optional[float] = None) -> None:
        with self._lock:
            self.last_seen = time.monotonic() if now is None else now
            for k in STATE_KEYS:
                if k in d:
                    self.state[k] = d[k]
            if d["ev"] != "STAT":
                self.events.append(d)
                del self.events[:-500]
        if self.log_path and d["ev"] != "STAT":
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(d, pc_time=time.time()), ensure_ascii=False) + "\n")
        if self.on_event and d["ev"] != "STAT":
            try:
                self.on_event(d)
            except Exception as e:  # 콜백 오류가 수신을 멈추면 안 됨
                print(f"[경고] 아두이노 이벤트 처리 오류: {e}", flush=True)

    def _loop(self) -> None:
        buf = b""
        while not self._stop.is_set():
            try:
                chunk = self.ser.readline()
            except Exception as e:
                print(f"[경고] 시리얼 읽기 오류: {e}", flush=True)
                time.sleep(1.0)
                continue
            if not chunk:
                continue
            buf += chunk
            if not buf.endswith(b"\n"):
                continue
            d = parse_line(buf)
            buf = b""
            if d is not None:
                self.handle(d)

    # ---- 송신 ----
    def send(self, cmd: str) -> None:
        self.ser.write((cmd.strip() + "\n").encode("ascii", errors="replace"))
        try:
            self.ser.flush()
        except Exception:
            pass

    def get(self, key: str, default=0):
        with self._lock:
            return self.state.get(key, default)

    def age(self) -> float:
        """마지막 수신 후 경과 초 (수신 없으면 inf)"""
        with self._lock:
            return float("inf") if self.last_seen is None else time.monotonic() - self.last_seen

    def wait_for(self, ev: str, timeout: float = 3.0) -> Optional[dict]:
        end = time.monotonic() + timeout
        n0 = len(self.events)
        while time.monotonic() < end:
            with self._lock:
                for d in self.events[n0:]:
                    if d["ev"] == ev:
                        return d
            time.sleep(0.02)
        return None

    def close(self) -> None:
        self._stop.set()
        self._th.join(timeout=1.0)
        try:
            self.ser.close()
        except Exception:
            pass


class ArduinoTrigger(TriggerSource):
    """아두이노 상태로 카메라 ON/OFF.

    field='cam'  : 아두이노 카메라 릴레이 상태를 따름(유지시간 포함, 기본)
    field='trig' : 조도+전류 트리거 상태만 따름
    link_timeout : 이 시간(초) 동안 수신 없으면 링크 끊김 -> failsafe_active 반환
    """

    def __init__(self, link: ArduinoLink, field: str = "cam", link_timeout: float = 5.0,
                 failsafe_active: bool = False):
        self.link = link
        self.field = field
        self.link_timeout = link_timeout
        self.failsafe_active = failsafe_active
        self._warned = False

    @property
    def link_ok(self) -> bool:
        return self.link.age() <= self.link_timeout

    def is_active(self) -> bool:
        if not self.link_ok:
            if not self._warned:
                print("[경고] 아두이노 수신 끊김", flush=True)
                self._warned = True
            return self.failsafe_active
        self._warned = False
        return bool(self.link.get(self.field, 0))

    def close(self) -> None:
        self.link.close()


class ArduinoZoneNotifier(Notifier):
    """영상 인식 결과(화재구역)를 아두이노로 회신 -> 상태 LED 빠른 점멸 (현장 확인용)"""

    def __init__(self, link: ArduinoLink):
        self.link = link

    def notify(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "FIRE_ON":
            self.link.send(f"ZONE {ev.get('zone_id', '?')} ON")
        elif t == "FIRE_OFF":
            self.link.send(f"ZONE {ev.get('zone_id', '?')} OFF")


def open_serial_trigger(spec: str, log_path: Optional[str] = None, failsafe_active: bool = False) -> ArduinoTrigger:
    port, baud = parse_spec(spec)
    link = ArduinoLink(port, baud, log_path=log_path,
                       on_event=lambda d: print(f"[아두이노] {d['ev']} lux={d.get('lux')} mA={d.get('ma')}", flush=True))
    link.send("PING")
    return ArduinoTrigger(link, failsafe_active=failsafe_active)
