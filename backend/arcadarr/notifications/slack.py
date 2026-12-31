"""Slack incoming-webhook channel.

We POST a single Block Kit message: a coloured header (via emoji) and a
section with the event detail. Falls back to plain text if Slack
rejects the blocks for any reason."""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from ..services import reach
from ..words import tr
from .base import render_default_text

URL_KEY = "notifications.slack.webhook_url"

EMOJI: dict[str, str] = {
    "imported": ":white_check_mark:",
    "import_failed": ":x:",
    "grab_failed": ":x:",
    "bad_dump_detected": ":warning:",
    "discovered": ":sparkles:",
    "test": ":bell:",
}


class SlackChannel:
    name = "slack"

    def __init__(self, webhook_url: str, *, timeout: float = 10.0):
        self.webhook_url = webhook_url
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> SlackChannel | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        if not url:
            return None
        return cls(webhook_url=str(url))

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        emoji = EMOJI.get(event, ":video_game:")
        title = ctx.get("title") or event.replace("_", " ").title()
        text = render_default_text(event, ctx)
        body = {
            "blocks": [
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f"{emoji} *{title}*\n{text}"},
                }
            ],
            "text": f"{emoji} {title} — {text}",  # fallback for clients that don't render blocks
        }
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(self.webhook_url, json=body)
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        try:
            self.send("test", {"title": "Arcadarr", "message": "Test from Settings."})
            return True, tr("Sent test message.")
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
