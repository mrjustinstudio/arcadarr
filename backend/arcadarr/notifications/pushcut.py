"""Pushcut channel: trigger a Pushcut notification on iOS.

Make a notification in the Pushcut app; use its name and your API key
(Pushcut > Account). Calls ``POST https://api.pushcut.io/v1/notifications/<name>``.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from .. import runtime_config
from .base import event_title, render_default_text, test_send

KEY_KEY = "notifications.pushcut.api_key"
NAME_KEY = "notifications.pushcut.notification_name"

SETTINGS_KEYS = (KEY_KEY, NAME_KEY)
SECRET_SETTINGS = (KEY_KEY,)

API = "https://api.pushcut.io/v1/notifications"


class PushcutChannel:
    name = "pushcut"

    def __init__(self, api_key: str, notification_name: str, *, timeout: float = 10.0):
        self.api_key = api_key
        self.notification_name = notification_name
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> PushcutChannel | None:
        key = runtime_config.get_with_fallback(KEY_KEY)
        name = runtime_config.get_with_fallback(NAME_KEY)
        if not key or not name:
            return None
        return cls(str(key), str(name))

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        body = {"title": event_title(event), "text": render_default_text(event, ctx)}
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(
                f"{API}/{quote(self.notification_name, safe='')}",
                json=body,
                headers={"API-Key": self.api_key},
            )
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Pushcut accepted the test notification.")
