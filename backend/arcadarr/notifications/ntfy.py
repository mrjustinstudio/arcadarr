"""ntfy.sh channel — POST to a topic URL with optional auth token.

Configurable in Settings as a topic URL like
``https://ntfy.sh/my-arcadarr`` (or a self-hosted instance). Tags map
events to short emoji-ish names for the ntfy phone push.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from ..services import reach
from ..words import tr
from .base import render_default_text

URL_KEY = "notifications.ntfy.topic_url"
TOKEN_KEY = "notifications.ntfy.token"

TAGS: dict[str, list[str]] = {
    "imported": ["white_check_mark", "video_game"],
    "import_failed": ["x"],
    "grab_failed": ["x"],
    "bad_dump_detected": ["warning"],
    "discovered": ["sparkles"],
    "test": ["bell"],
}


class NtfyChannel:
    name = "ntfy"

    def __init__(self, topic_url: str, token: str | None = None, *, timeout: float = 10.0):
        self.topic_url = topic_url
        self.token = token
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> NtfyChannel | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        if not url:
            return None
        token = runtime_config.get_with_fallback(TOKEN_KEY)
        return cls(topic_url=str(url), token=str(token) if token else None)

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        text = render_default_text(event, ctx)
        headers: dict[str, str] = {
            "Title": str(ctx.get("title") or "Arcadarr"),
            "Tags": ",".join(TAGS.get(event, [])),
            "Priority": "default",
        }
        if event in {"import_failed", "grab_failed", "bad_dump_detected"}:
            headers["Priority"] = "high"
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(self.topic_url, content=text.encode("utf-8"), headers=headers)
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        try:
            self.send("test", {"title": "Arcadarr", "message": "Test from Settings."})
            return True, tr("Sent test push.")
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
