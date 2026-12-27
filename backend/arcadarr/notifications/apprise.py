"""Apprise channel: hand the message to an Apprise API server.

Apprise (https://github.com/caronc/apprise-api) fans out to 100+ services.
Either name a saved configuration key (``POST <url>/notify/<key>``) or give
Apprise URLs directly (``POST <url>/notify`` with ``urls``). Tags narrow
which saved services get it.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from .base import PROBLEM_EVENTS, event_title, render_default_text, test_send

URL_KEY = "notifications.apprise.url"
CONFIG_KEY = "notifications.apprise.config_key"
URLS_KEY = "notifications.apprise.notify_urls"
TAGS_KEY = "notifications.apprise.tags"

SETTINGS_KEYS = (URL_KEY, CONFIG_KEY, URLS_KEY, TAGS_KEY)
SECRET_SETTINGS = (URLS_KEY,)


class AppriseChannel:
    name = "apprise"

    def __init__(
        self, url: str, config_key: str = "", notify_urls: str = "", tags: str = "", *, timeout=10.0
    ):
        self.url = url.rstrip("/")
        self.config_key = config_key
        self.notify_urls = notify_urls
        self.tags = tags
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> AppriseChannel | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        key = runtime_config.get_with_fallback(CONFIG_KEY)
        urls = runtime_config.get_with_fallback(URLS_KEY)
        if not url or not (key or urls):
            return None
        return cls(
            str(url), str(key or ""), str(urls or ""), str(runtime_config.get_with_fallback(TAGS_KEY) or "")
        )

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        body: dict[str, Any] = {
            "title": event_title(event),
            "body": render_default_text(event, ctx),
            "type": "failure" if event in PROBLEM_EVENTS else ("success" if event == "imported" else "info"),
        }
        if self.tags:
            body["tag"] = self.tags
        if self.config_key:
            target = f"{self.url}/notify/{self.config_key}"
        else:
            target = f"{self.url}/notify"
            body["urls"] = self.notify_urls
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(target, json=body)
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Apprise accepted the test message.")
