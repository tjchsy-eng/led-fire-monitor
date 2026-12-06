"""카메라 시작/정지 트리거 인터페이스.

2단계: 주경종 전류 감지(CT 센서 등) -> CurrentSensorTrigger 구현 후 교체.
"""
from __future__ import annotations

import os
import threading
import time
from abc import ABC, abstractmethod
from typing import Optional, Union

import cv2


class TriggerSource(ABC):
    @abstractmethod
    def is_active(self) -> bool:
        """True 이면 카메라 ON / 분석 시작"""

    def close(self) -> None:
        pass


class AlwaysOnTrigger(TriggerSource):
    def is_active(self) -> bool:
        return True


class ManualTrigger(TriggerSource):
    """코드/외부 API에서 set()/clear() 로 제어"""
    def __init__(self, active: bool = False):
        self._ev = threading.Event()
        if active:
            self._ev.set()

    def set(self) -> None:
        self._ev.set()

    def clear(self) -> None:
        self._ev.clear()

    def is_active(self) -> bool:
        return self._ev.is_set()


class FileFlagTrigger(TriggerSource):
    """지정 파일이 존재하는 동안 활성 (외부 프로그램 연동 테스트용)"""
    def __init__(self, path: str):
        self.path = path

    def is_active(self) -> bool:
        return os.path.exists(self.path)


class CurrentSensorTrigger(TriggerSource):
    """[2단계 예정] 주경종 전류 감지 트리거.

    read_current() 만 하드웨어(ADC/GPIO/Modbus 등)에 맞게 구현하면 된다.
    """
    def __init__(self, threshold_amp: float = 0.05, channel: int = 0):
        self.threshold_amp = threshold_amp
        self.channel = channel

    def read_current(self) -> float:
        raise NotImplementedError("주경종 전류 센서 연동은 2단계에서 구현")

    def is_active(self) -> bool:
        return self.read_current() >= self.threshold_amp


class SimulatedSensor:
    """실험용 센서 (set/clear 로 상태 지정)"""
    def __init__(self, name: str, active: bool = False):
        self.name = name
        self._ev = threading.Event()
        if active:
            self._ev.set()

    def set(self) -> None:
        self._ev.set()

    def clear(self) -> None:
        self._ev.clear()

    def read(self) -> bool:
        return self._ev.is_set()


class FileSensor:
    """파일이 존재하면 감지 (외부 프로그램/수동 실험용)"""
    def __init__(self, path: str):
        self.path = path

    def read(self) -> bool:
        return os.path.exists(self.path)


class DualSensorTrigger(TriggerSource):
    """대표화재램프 조도센서 AND 주경종 전류센서 -> 카메라 ON / 구역 인식 시작.

    lux_sensor, current_sensor: read() -> bool 을 가진 객체.
    실제 하드웨어는 read() 만 구현 (예: 조도 ADC >= 임계값, CT 전류 >= 임계값).
    """
    def __init__(self, lux_sensor, current_sensor):
        self.lux = lux_sensor
        self.current = current_sensor

    def is_active(self) -> bool:
        return bool(self.lux.read()) and bool(self.current.read())


class CameraController:
    """트리거에 따라 카메라를 켜고/끄는 관리자 (카메라 수명 보호).

    hold_seconds: 트리거 해제 후에도 이 시간 동안 카메라 유지.
    """
    def __init__(self, source: Union[int, str], trigger: TriggerSource,
                 hold_seconds: float = 60.0, width: Optional[int] = None,
                 height: Optional[int] = None, clock=time.monotonic, open_retry: bool = False):
        self.source = source
        self.trigger = trigger
        self.hold_seconds = hold_seconds
        self.width = width
        self.height = height
        self.clock = clock
        self.cap: Optional[cv2.VideoCapture] = None
        self._last_active: Optional[float] = None
        self.open_retry = open_retry  # True: 열기 실패 시 예외 대신 다음 update()에서 재시도 (릴레이로 카메라 전원 투입 직후)
        self._open_fail = 0

    @property
    def is_open(self) -> bool:
        return self.cap is not None

    def _open(self) -> None:
        cap = cv2.VideoCapture(self.source)
        if not cap.isOpened():
            raise RuntimeError(f"카메라/영상 열기 실패: {self.source}")
        if self.width:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        if self.height:
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self.cap = cap

    def release(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def update(self) -> bool:
        """트리거 상태를 반영. 반환: 카메라 열림 여부"""
        now = self.clock()
        if self.trigger.is_active():
            self._last_active = now
            if not self.is_open:
                try:
                    self._open()
                    self._open_fail = 0
                except RuntimeError:
                    if not self.open_retry:
                        raise
                    self._open_fail += 1
                    if self._open_fail == 1:
                        print("[대기] 카메라 전원 투입 후 인식 대기 중...", flush=True)
        elif self.is_open and (self._last_active is None or now - self._last_active >= self.hold_seconds):
            self.release()
        return self.is_open

    def fps(self) -> float:
        if self.cap is None:
            return 0.0
        f = self.cap.get(cv2.CAP_PROP_FPS)
        return f if f and f > 0 else 15.0

    def read(self):
        if self.cap is None:
            return None
        ok, frame = self.cap.read()
        return frame if ok else None
