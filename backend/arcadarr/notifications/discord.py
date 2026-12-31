"""Discord webhook channel.

Renders ``imported`` / ``import_failed`` / ``bad_dump_detected`` as
small coloured embeds, falls back to plain content for everything else.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from ..services import reach
from ..words import tr
from .base import render_default_text

URL_KEY = "notifications.discord.webhook_url"

EMBED_COLORS: dict[str, int] = {
    "imported": 0x22C55E,  # green
    "import_failed": 0xEF4444,  # red
    "grab_failed": 0xEF4444,
    "bad_dump_detected": 0xF59E0B,  # amber
    "discovered": 0x3B82F6,  # blue
    "test": 0xA855F7,  # purple
}


class DiscordChannel:
    name = "discord"

    def __init__(self, webhook_url: str, *, timeout: float = 10.0):
        self.webhook_url = webhook_url
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> DiscordChannel | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        if not url:
            return None
        return cls(webhook_url=str(url))

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        title = ctx.get("title") or event.replace("_", " ").title()
        text = render_default_text(event, ctx)
        embed = {
            "title": title,
            "description": text,
            "color": EMBED_COLORS.get(event, 0x6B7280),
            "fields": [
                {"name": k, "value": str(v), "inline": True}
                for k, v in ctx.items()
                if k != "title" and v is not None and len(str(v)) <= 1000
            ][:6],
        }
        body = {"username": "Arcadarr", "embeds": [embed]}
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(self.webhook_url, json=body)
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        try:
            self.send("test", {"title": "Arcadarr", "message": "Test from Settings."})
            return True, tr("Sent test embed.")
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from Discord.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
