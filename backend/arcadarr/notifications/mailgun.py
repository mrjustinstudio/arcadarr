"""Mailgun channel: email through Mailgun's API.

API key and sending domain from Mailgun; turn on the EU region for domains
made in Mailgun's EU. Calls ``POST https://api.mailgun.net/v3/<domain>/messages``
with basic auth (``api`` / key).
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from .base import event_title, render_default_text, test_send

KEY_KEY = "notifications.mailgun.api_key"
DOMAIN_KEY = "notifications.mailgun.domain"
FROM_KEY = "notifications.mailgun.from_addr"
TO_KEY = "notifications.mailgun.to_addr"
EU_KEY = "notifications.mailgun.eu_region"

SETTINGS_KEYS = (KEY_KEY, DOMAIN_KEY, FROM_KEY, TO_KEY, EU_KEY)
SECRET_SETTINGS = (KEY_KEY,)


class MailgunChannel:
    name = "mailgun"

    def __init__(
        self, api_key: str, domain: str, from_addr: str, to_addr: str, eu: bool = False, *, timeout=15.0
    ):
        self.api_key = api_key
        self.domain = domain
        self.from_addr = from_addr
        self.to_addr = to_addr
        self.base = "https://api.eu.mailgun.net" if eu else "https://api.mailgun.net"
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> MailgunChannel | None:
        vals = [runtime_config.get_with_fallback(k) for k in (KEY_KEY, DOMAIN_KEY, FROM_KEY, TO_KEY)]
        if not all(vals):
            return None
        eu = str(runtime_config.get_with_fallback(EU_KEY) or "").lower() in ("true", "1", "yes")
        return cls(*(str(v) for v in vals), eu=eu)

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        form = {
            "from": self.from_addr,
            "to": [a.strip() for a in self.to_addr.split(",") if a.strip()],
            "subject": f"[Arcadarr] {event_title(event)}",
            "text": render_default_text(event, ctx),
        }
        with httpx.Client(timeout=self._timeout, auth=("api", self.api_key)) as h:
            res = h.post(f"{self.base}/v3/{self.domain}/messages", data=form)
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Mailgun accepted the test email.")
