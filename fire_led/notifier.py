"""화재 알림 출력 (콘솔 / JSONL 로그 / 웹훅)."""
from __future__ import annotations

import json
import os
import urllib.request
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Iterable, List


def format_event(ev: dict) -> str:
    loc = f" ({ev['location']})" if ev.get("location") else ""
    if ev["type"] == "FIRE_ON":
        return f"[화재 발생] {ev['zone_name']}{loc} - LED {ev['mode']} 감지 (t={ev['ts']}s)"
    if ev.get("mode") == "문자":
        tag = {"FIRE_ON": "화재 발생(문자)", "EQUIP_ON": "설비 동작(문자)"}.get(ev["type"], "복구(문자)")
        return f"[{tag}] {ev['zone_name']}: {ev.get('message', '')} (t={ev['ts']}s)"
    if ev["type"] == "FIRE_MODE":
        return f"[표시 변경] {ev['zone_name']}{loc} - LED {ev['mode']} (t={ev['ts']}s)"
    return f"[화재 복구] {ev['zone_name']}{loc} - LED 소등 (t={ev['ts']}s)"


class Notifier(ABC):
    @abstractmethod
    def notify(self, ev: dict) -> None: ...


class ConsoleNotifier(Notifier):
    def notify(self, ev: dict) -> None:
        print(format_event(ev), flush=True)


class JsonlNotifier(Notifier):
    def __init__(self, path: str):
        self.path = path
        d = os.path.dirname(os.path.abspath(path))
        os.makedirs(d, exist_ok=True)

    def notify(self, ev: dict) -> None:
        rec = dict(ev, wallclock=datetime.now().isoformat(timespec="seconds"), message=format_event(ev))
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


class WebhookNotifier(Notifier):
    """JSON POST (문자/카톡/관제서버 연동용)"""
    def __init__(self, url: str, timeout: float = 5.0):
        self.url = url
        self.timeout = timeout

    def notify(self, ev: dict) -> None:
        body = json.dumps(dict(ev, message=format_event(ev)), ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=self.timeout).read()
        except Exception as e:  # 알림 실패가 감시를 멈추면 안 됨
            print(f"[경고] 웹훅 전송 실패: {e}", flush=True)


class MultiNotifier(Notifier):
    def __init__(self, notifiers: Iterable[Notifier]):
        self.notifiers: List[Notifier] = list(notifiers)

    def notify(self, ev: dict) -> None:
        for n in self.notifiers:
            n.notify(ev)
