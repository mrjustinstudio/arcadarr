"""Join (joaoapps) channel: push to Android or desktop devices.

API key from joinjoaomgcd.appspot.com; device ids comma-separated, or
``group.all`` (the default) for every device. Calls Join's ``sendPush``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..words import tr
from .base import event_title, render_default_text, test_send

KEY_KEY = "notifications.join.api_key"
DEVICES_KEY = "notifications.join.device_ids"

SETTINGS_KEYS = (KEY_KEY, DEVICES_KEY)
SECRET_SETTINGS = (KEY_KEY,)

API = "https://joinjoaomgcd.appspot.com/_ah/api/messaging/v1/sendPush"


class JoinChannel:
    name = "join"

    def __init__(self, api_key: str, device_ids: str = "group.all", *, timeout: float = 10.0):
        self.api_key = api_key
        self.device_ids = device_ids or "group.all"
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> JoinChannel | None:
        key = runtime_config.get_with_fallback(KEY_KEY)
        if not key:
            return None
        return cls(str(key), str(runtime_config.get_with_fallback(DEVICES_KEY) or "group.all"))

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        params = {
            "apikey": self.api_key,
            "title": event_title(event),
            "text": render_default_text(event, ctx),
        }
        ids = self.device_ids
        params["deviceIds" if "," in ids else "deviceId"] = ids
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(API, data=params)
            res.raise_for_status()
            data = outside_json.of(res) if res.content else {}
        if data.get("success") is False:
            raise httpx.HTTPError(tr("Join: {value}", value=data.get("errorMessage", "refused")))
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Join accepted the test push.")
