import os
import shutil
import subprocess
import time

import pytest

from fire_led.__main__ import _trigger
from fire_led.serial_trigger import (ArduinoLink, ArduinoTrigger, ArduinoZoneNotifier, parse_line,
                                     parse_spec)
from fire_led.trigger import CameraController

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = os.path.join(ROOT, "arduino", "test_host")


class FakeSerial:
    def __init__(self, lines=()):
        self.lines = [l if l.endswith("\n") else l + "\n" for l in lines]
        self.written = []

    hold = False

    def readline(self):
        if self.lines and not self.hold:
            return self.lines.pop(0).encode()
        time.sleep(0.01)
        return b""

    def write(self, b):
        self.written.append(b.decode())

    def flush(self):
        pass

    def close(self):
        pass


def wait_until(fn, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.01)
    return False


def test_parse_line():
    assert parse_line(b'{"ev":"TRIG_ON","lux":250.0}\r\n') == {"ev": "TRIG_ON", "lux": 250.0}
    assert parse_line("garbage") is None
    assert parse_line('{"ev":"X"') is None
    assert parse_line('{"lux":1}') is None
    assert parse_spec("COM3") == ("COM3", 115200)
    assert parse_spec("/dev/ttyACM0@9600") == ("/dev/ttyACM0", 9600)


def test_link_state_and_trigger():
    ser = FakeSerial(['{"ev":"BOOT","fw":"1.0.0"}', "noise", '{"ev":"STAT","cam":0,"trig":0,"lux":5}',
                      '{"ev":"TRIG_ON","cam":1,"trig":1,"lux":250,"ma":85}'])
    seen = []
    link = ArduinoLink(ser=ser, on_event=seen.append)
    trig = ArduinoTrigger(link)
    assert wait_until(lambda: link.get("cam") == 1)
    assert trig.is_active()
    assert [d["ev"] for d in seen] == ["BOOT", "TRIG_ON"]  # STAT 는 콜백 제외
    link.handle({"ev": "CAM_OFF", "cam": 0, "trig": 0})
    assert not trig.is_active()
    link.close()


def test_link_timeout_failsafe():
    link = ArduinoLink(ser=FakeSerial())
    assert not ArduinoTrigger(link).is_active()  # 수신 없음
    assert ArduinoTrigger(link, failsafe_active=True).is_active()
    link.handle({"ev": "STAT", "cam": 1}, now=time.monotonic() - 10)
    assert not ArduinoTrigger(link, link_timeout=5).link_ok
    link.handle({"ev": "STAT", "cam": 1})
    assert ArduinoTrigger(link).is_active()
    link.close()


def test_zone_notifier_sends_commands():
    ser = FakeSerial()
    link = ArduinoLink(ser=ser)
    n = ArduinoZoneNotifier(link)
    n.notify({"type": "FIRE_ON", "zone_id": "Z03"})
    n.notify({"type": "FIRE_MODE", "zone_id": "Z03"})
    n.notify({"type": "FIRE_OFF", "zone_id": "Z03"})
    assert ser.written == ["ZONE Z03 ON\n", "ZONE Z03 OFF\n"]
    link.close()


def test_pyserial_loopback_and_cli_spec():
    pytest.importorskip("serial")
    trig = _trigger("serial:loop://", log=None)
    assert isinstance(trig, ArduinoTrigger)
    trig.link.send('{"ev":"CAM_ON","cam":1,"trig":1}')  # loop:// 는 보낸 내용이 그대로 수신됨
    assert wait_until(lambda: trig.is_active())
    trig.close()


def test_camera_open_retry(tmp_path):
    class On:
        def is_active(self):
            return True
    missing = str(tmp_path / "no_camera.avi")
    with pytest.raises(RuntimeError):
        CameraController(missing, On()).update()
    ctl = CameraController(missing, On(), open_retry=True)
    assert ctl.update() is False and ctl.update() is False


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ 없음")
def test_firmware_sim_end_to_end(tmp_path):
    """실제 펌웨어(.ino)를 PC에서 빌드/실행 -> 출력 시리얼을 PC 연동 코드로 해석"""
    exe = str(tmp_path / "fw_sim")
    subprocess.run(["g++", "-std=c++11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                    "-I", os.path.join(HOST, "mock"), "-o", exe, os.path.join(HOST, "sim_main.cpp")], check=True)
    with open(os.path.join(HOST, "scenario_fire.txt"), "rb") as f:
        out = subprocess.run([exe], stdin=f, capture_output=True, check=True).stdout.decode().splitlines()
    ser = FakeSerial([l for l in out if "_RELAY" not in l])
    ser.hold = True
    states, holder = [], {}
    link = ArduinoLink(ser=ser, on_event=lambda d: states.append((d["ev"], holder["t"].is_active())))
    holder["t"] = ArduinoTrigger(link)
    ser.hold = False
    assert wait_until(lambda: not ser.lines, 5)
    time.sleep(0.1)
    evs = [e for e, _ in states]
    assert evs[0] == "BOOT"
    i_on, i_off = evs.index("CAM_ON"), evs.index("CAM_OFF")
    assert evs.index("LAMP_ON") < evs.index("CUR_ON") <= i_on < i_off
    assert dict(states)["CAM_ON"] is True and dict(states)["CAM_OFF"] is False
    assert "FAULT" in evs and "PONG" in evs and "ERR" in evs
    flts = [parse_line(l).get("flt") for l in out if '"FAULT"' in l]
    assert flts[-1] == 2  # 클램프 live-zero 상실(단선) 검출
    relay = [parse_line(l) for l in out if '"_RELAY"' in l]
    assert [r["level"] for r in relay] == [1, 0, 1, 0, 1]  # OFF(부팅) -> 화재 ON -> OFF -> 시험버튼 ON -> OFF
    link.close()
