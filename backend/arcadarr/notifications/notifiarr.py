"""Notifiarr channel: passthrough notification to your Discord.

API key from notifiarr.com (Profile > API Keys) and the Discord channel id
to post in. Calls ``POST https://notifiarr.com/api/v1/notification/passthrough``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from .base import PROBLEM_EVENTS, event_title, render_default_text, test_send

KEY_KEY = "notifications.notifiarr.api_key"
CHANNEL_KEY = "notifications.notifiarr.discord_channel"

SETTINGS_KEYS = (KEY_KEY, CHANNEL_KEY)
SECRET_SETTINGS = (KEY_KEY,)

API = "https://notifiarr.com/api/v1/notification/passthrough"


class NotifiarrChannel:
    name = "notifiarr"

    def __init__(self, api_key: str, discord_channel: str, *, timeout: float = 10.0):
        self.api_key = api_key
        self.discord_channel = discord_channel
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> NotifiarrChannel | None:
        key = runtime_config.get_with_fallback(KEY_KEY)
        channel = runtime_config.get_with_fallback(CHANNEL_KEY)
        if not key or not channel:
            return None
        return cls(str(key), str(channel))

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        color = "E74C3C" if event in PROBLEM_EVENTS else ("2ECC71" if event == "imported" else "9B59B6")
        body = {
            "notification": {"update": False, "name": "Arcadarr", "event": event},
            "discord": {
                "color": color,
                "text": {"title": event_title(event), "description": render_default_text(event, ctx)},
                "ids": {"channel": int(self.discord_channel)},
            },
        }
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(API, json=body, headers={"x-api-key": self.api_key})
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Notifiarr accepted the test message.")
