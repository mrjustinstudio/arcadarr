"""Simplepush channel: push to the Simplepush app.

Key from the app; an optional event name picks the app's per-event
sound/vibration. Calls ``POST https://api.simplepush.io/send``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..words import tr
from .base import event_title, render_default_text, test_send

KEY_KEY = "notifications.simplepush.key"
EVENT_KEY = "notifications.simplepush.event"

SETTINGS_KEYS = (KEY_KEY, EVENT_KEY)
SECRET_SETTINGS = (KEY_KEY,)

API = "https://api.simplepush.io/send"


class SimplepushChannel:
    name = "simplepush"

    def __init__(self, key: str, event: str = "", *, timeout: float = 10.0):
        self.key = key
        self.event = event
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> SimplepushChannel | None:
        key = runtime_config.get_with_fallback(KEY_KEY)
        if not key:
            return None
        return cls(str(key), str(runtime_config.get_with_fallback(EVENT_KEY) or ""))

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        body = {"key": self.key, "title": event_title(event), "msg": render_default_text(event, ctx)}
        if self.event:
            body["event"] = self.event
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(API, json=body)
            res.raise_for_status()
            data = outside_json.of(res) if res.content else {}
        if data.get("status") not in (None, "OK"):
            raise httpx.HTTPError(tr("Simplepush: {value}", value=data.get("message", data.get("status"))))
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Simplepush accepted the test push.")
