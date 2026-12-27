"""Pushbullet channel: a note push to your devices.

Access token from Pushbullet > Settings > Account. Optionally one device
(its iden) or a channel tag. Calls ``POST https://api.pushbullet.com/v2/pushes``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from .base import event_title, render_default_text, test_send

TOKEN_KEY = "notifications.pushbullet.access_token"
DEVICE_KEY = "notifications.pushbullet.device_iden"
CHANNEL_KEY = "notifications.pushbullet.channel_tag"

SETTINGS_KEYS = (TOKEN_KEY, DEVICE_KEY, CHANNEL_KEY)
SECRET_SETTINGS = (TOKEN_KEY,)

API = "https://api.pushbullet.com/v2/pushes"


class PushbulletChannel:
    name = "pushbullet"

    def __init__(self, access_token: str, device_iden: str = "", channel_tag: str = "", *, timeout=10.0):
        self.access_token = access_token
        self.device_iden = device_iden
        self.channel_tag = channel_tag
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> PushbulletChannel | None:
        token = runtime_config.get_with_fallback(TOKEN_KEY)
        if not token:
            return None
        return cls(
            str(token),
            str(runtime_config.get_with_fallback(DEVICE_KEY) or ""),
            str(runtime_config.get_with_fallback(CHANNEL_KEY) or ""),
        )

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        body = {"type": "note", "title": event_title(event), "body": render_default_text(event, ctx)}
        if self.device_iden:
            body["device_iden"] = self.device_iden
        elif self.channel_tag:
            body["channel_tag"] = self.channel_tag
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(API, json=body, headers={"Access-Token": self.access_token})
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Pushbullet accepted the test push.")
