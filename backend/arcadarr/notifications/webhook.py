"""Generic JSON webhook.

POSTs ``{"event": "...", "context": {...}}`` to a configured URL.
Optional ``Authorization`` header for ops who need a bearer token in
front of their receiver."""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from ..services import reach
from ..words import tr

URL_KEY = "notifications.webhook.url"
AUTH_KEY = "notifications.webhook.auth_header"


class WebhookChannel:
    name = "webhook"

    def __init__(self, url: str, auth_header: str | None = None, *, timeout: float = 10.0):
        self.url = url
        self.auth_header = auth_header
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> WebhookChannel | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        if not url:
            return None
        auth = runtime_config.get_with_fallback(AUTH_KEY)
        return cls(url=str(url), auth_header=str(auth) if auth else None)

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        headers = {"Content-Type": "application/json"}
        if self.auth_header:
            headers["Authorization"] = self.auth_header
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(self.url, json={"event": event, "context": ctx}, headers=headers)
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        try:
            self.send("test", {"title": "Arcadarr", "message": "Test from Settings."})
            return True, tr("Webhook accepted the request.")
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
