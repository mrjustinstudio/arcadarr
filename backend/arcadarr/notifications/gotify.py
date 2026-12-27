"""Gotify channel: push to a self-hosted Gotify server.

Make an application in Gotify; its token goes in ``X-Gotify-Key``.
Calls ``POST <url>/message``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from .base import PROBLEM_EVENTS, event_title, render_default_text, test_send

URL_KEY = "notifications.gotify.url"
TOKEN_KEY = "notifications.gotify.app_token"
PRIORITY_KEY = "notifications.gotify.priority"

SETTINGS_KEYS = (URL_KEY, TOKEN_KEY, PRIORITY_KEY)
SECRET_SETTINGS = (TOKEN_KEY,)


class GotifyChannel:
    name = "gotify"

    def __init__(self, url: str, app_token: str, priority: int = 5, *, timeout: float = 10.0):
        self.url = url.rstrip("/")
        self.app_token = app_token
        self.priority = priority
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> GotifyChannel | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        token = runtime_config.get_with_fallback(TOKEN_KEY)
        if not url or not token:
            return None
        try:
            prio = int(runtime_config.get_with_fallback(PRIORITY_KEY) or 5)
        except ValueError:
            prio = 5
        return cls(str(url), str(token), prio)

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        body = {
            "title": event_title(event),
            "message": render_default_text(event, ctx),
            "priority": max(self.priority, 8) if event in PROBLEM_EVENTS else self.priority,
        }
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(f"{self.url}/message", json=body, headers={"X-Gotify-Key": self.app_token})
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Gotify accepted the test message.")
