"""Pushover channel.

Pushover requires an application *token* and a recipient *user key*.
Both are sensitive. We POST a form body to ``api.pushover.net``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from ..services import reach
from ..words import tr
from .base import render_default_text

API = "https://api.pushover.net/1/messages.json"

TOKEN_KEY = "notifications.pushover.app_token"
USER_KEY = "notifications.pushover.user_key"


class PushoverChannel:
    name = "pushover"

    def __init__(self, app_token: str, user_key: str, *, timeout: float = 10.0):
        self.app_token = app_token
        self.user_key = user_key
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> PushoverChannel | None:
        token = runtime_config.get_with_fallback(TOKEN_KEY)
        user = runtime_config.get_with_fallback(USER_KEY)
        if not token or not user:
            return None
        return cls(app_token=str(token), user_key=str(user))

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        priority = 1 if event in {"import_failed", "grab_failed", "bad_dump_detected"} else 0
        body = {
            "token": self.app_token,
            "user": self.user_key,
            "title": str(ctx.get("title") or f"Arcadarr · {event}"),
            "message": render_default_text(event, ctx),
            "priority": priority,
        }
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(API, data=body)
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        try:
            self.send("test", {"title": "Arcadarr", "message": "Test from Settings."})
            return True, tr("Sent test push.")
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
