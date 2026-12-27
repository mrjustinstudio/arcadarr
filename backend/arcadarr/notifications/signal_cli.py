"""Signal channel, through signal-cli-rest-api.

Needs a running https://github.com/bbernhard/signal-cli-rest-api with a
registered or linked number. Calls ``POST <url>/v2/send`` with the sender
number and recipients (numbers or group ids, comma-separated). Optional
basic auth for a proxy in front of it.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from .base import event_title, render_default_text, test_send

URL_KEY = "notifications.signal.url"
NUMBER_KEY = "notifications.signal.sender_number"
RECIPIENTS_KEY = "notifications.signal.recipients"
USER_KEY = "notifications.signal.username"
PASS_KEY = "notifications.signal.password"

SETTINGS_KEYS = (URL_KEY, NUMBER_KEY, RECIPIENTS_KEY, USER_KEY, PASS_KEY)
SECRET_SETTINGS = (PASS_KEY,)


class SignalChannel:
    name = "signal"

    def __init__(
        self, url: str, sender: str, recipients: list[str], username="", password="", *, timeout=15.0
    ):
        self.url = url.rstrip("/")
        self.sender = sender
        self.recipients = recipients
        self.auth = (username, password) if username or password else None
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> SignalChannel | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        sender = runtime_config.get_with_fallback(NUMBER_KEY)
        recipients = [
            r.strip() for r in str(runtime_config.get_with_fallback(RECIPIENTS_KEY) or "").split(",")
        ]
        recipients = [r for r in recipients if r]
        if not url or not sender or not recipients:
            return None
        return cls(
            str(url),
            str(sender),
            recipients,
            str(runtime_config.get_with_fallback(USER_KEY) or ""),
            str(runtime_config.get_with_fallback(PASS_KEY) or ""),
        )

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        body = {
            "message": f"{event_title(event)}\n{render_default_text(event, ctx)}",
            "number": self.sender,
            "recipients": self.recipients,
        }
        with httpx.Client(timeout=self._timeout, auth=self.auth) as h:
            res = h.post(f"{self.url}/v2/send", json=body)
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "signal-cli sent the test message.")
