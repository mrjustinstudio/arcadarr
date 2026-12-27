"""SendGrid channel: email through SendGrid's v3 API.

API key with Mail Send permission, and a verified sender address. Calls
``POST https://api.sendgrid.com/v3/mail/send`` (``202`` on success).
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from .base import event_title, render_default_text, test_send

KEY_KEY = "notifications.sendgrid.api_key"
FROM_KEY = "notifications.sendgrid.from_addr"
TO_KEY = "notifications.sendgrid.to_addr"

SETTINGS_KEYS = (KEY_KEY, FROM_KEY, TO_KEY)
SECRET_SETTINGS = (KEY_KEY,)

API = "https://api.sendgrid.com/v3/mail/send"


class SendGridChannel:
    name = "sendgrid"

    def __init__(self, api_key: str, from_addr: str, to_addr: str, *, timeout: float = 15.0):
        self.api_key = api_key
        self.from_addr = from_addr
        self.to_addr = to_addr
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> SendGridChannel | None:
        vals = [runtime_config.get_with_fallback(k) for k in (KEY_KEY, FROM_KEY, TO_KEY)]
        if not all(vals):
            return None
        return cls(*(str(v) for v in vals))

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        body = {
            "personalizations": [
                {"to": [{"email": a.strip()} for a in self.to_addr.split(",") if a.strip()]}
            ],
            "from": {"email": self.from_addr, "name": "Arcadarr"},
            "subject": f"[Arcadarr] {event_title(event)}",
            "content": [{"type": "text/plain", "value": render_default_text(event, ctx)}],
        }
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(API, json=body, headers={"Authorization": f"Bearer {self.api_key}"})
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "SendGrid accepted the test email.")
