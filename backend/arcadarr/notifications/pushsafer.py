"""Pushsafer channel: push to iOS, Android and desktop.

Private key from pushsafer.com; device id or group (``a`` = all, the
default). Calls ``POST https://www.pushsafer.com/api``; the JSON answer has
``status: 1`` on success.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..words import tr
from .base import PROBLEM_EVENTS, event_title, render_default_text, test_send

KEY_KEY = "notifications.pushsafer.private_key"
DEVICE_KEY = "notifications.pushsafer.device"

SETTINGS_KEYS = (KEY_KEY, DEVICE_KEY)
SECRET_SETTINGS = (KEY_KEY,)

API = "https://www.pushsafer.com/api"


class PushsaferChannel:
    name = "pushsafer"

    def __init__(self, private_key: str, device: str = "a", *, timeout: float = 10.0):
        self.private_key = private_key
        self.device = device or "a"
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> PushsaferChannel | None:
        key = runtime_config.get_with_fallback(KEY_KEY)
        if not key:
            return None
        return cls(str(key), str(runtime_config.get_with_fallback(DEVICE_KEY) or "a"))

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        form = {
            "k": self.private_key,
            "d": self.device,
            "t": event_title(event),
            "m": render_default_text(event, ctx),
            "pr": "2" if event in PROBLEM_EVENTS else "0",
        }
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(API, data=form)
            res.raise_for_status()
            data = outside_json.of(res) if res.content else {}
        if str(data.get("status")) != "1":
            raise httpx.HTTPError(tr("Pushsafer: {value}", value=data.get("error", "refused")))
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Pushsafer accepted the test push.")
