"""Prowl channel: push to iOS through prowlapp.com.

API key from prowlapp.com > API Keys. Calls ``POST .../publicapi/add``;
the answer is XML with ``<success code="200">``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from ..words import tr
from .base import PROBLEM_EVENTS, event_title, render_default_text, test_send

KEY_KEY = "notifications.prowl.api_key"
PRIORITY_KEY = "notifications.prowl.priority"

SETTINGS_KEYS = (KEY_KEY, PRIORITY_KEY)
SECRET_SETTINGS = (KEY_KEY,)

API = "https://api.prowlapp.com/publicapi/add"


class ProwlChannel:
    name = "prowl"

    def __init__(self, api_key: str, priority: int = 0, *, timeout: float = 10.0):
        self.api_key = api_key
        self.priority = max(-2, min(2, priority))
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> ProwlChannel | None:
        key = runtime_config.get_with_fallback(KEY_KEY)
        if not key:
            return None
        try:
            prio = int(runtime_config.get_with_fallback(PRIORITY_KEY) or 0)
        except ValueError:
            prio = 0
        return cls(str(key), prio)

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        form = {
            "apikey": self.api_key,
            "application": "Arcadarr",
            "event": event_title(event),
            "description": render_default_text(event, ctx),
            "priority": str(max(self.priority, 1) if event in PROBLEM_EVENTS else self.priority),
        }
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(API, data=form)
            res.raise_for_status()
        if 'code="200"' not in res.text:
            raise httpx.HTTPError(tr("Prowl refused the message: {value}", value=res.text[:200]))
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Prowl accepted the test push.")
