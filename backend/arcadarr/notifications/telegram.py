"""Telegram channel: a bot posts to a chat.

Make a bot with @BotFather (it gives the token), add it to the chat, and
use the chat's id (``-100...`` for groups and channels). Calls
``https://api.telegram.org/bot<token>/sendMessage``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from .base import PROBLEM_EVENTS, event_title, render_default_text, test_send

TOKEN_KEY = "notifications.telegram.bot_token"
CHAT_KEY = "notifications.telegram.chat_id"
TOPIC_KEY = "notifications.telegram.topic_id"

SETTINGS_KEYS = (TOKEN_KEY, CHAT_KEY, TOPIC_KEY)
SECRET_SETTINGS = (TOKEN_KEY,)

API = "https://api.telegram.org"


class TelegramChannel:
    name = "telegram"

    def __init__(self, bot_token: str, chat_id: str, topic_id: str = "", *, timeout: float = 10.0):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.topic_id = topic_id
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> TelegramChannel | None:
        token = runtime_config.get_with_fallback(TOKEN_KEY)
        chat = runtime_config.get_with_fallback(CHAT_KEY)
        if not token or not chat:
            return None
        return cls(str(token), str(chat), str(runtime_config.get_with_fallback(TOPIC_KEY) or ""))

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        body: dict[str, Any] = {
            "chat_id": self.chat_id,
            "text": f"{event_title(event)}\n{render_default_text(event, ctx)}",
            "disable_notification": event not in PROBLEM_EVENTS and event != "test",
        }
        if self.topic_id:
            body["message_thread_id"] = int(self.topic_id)
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(f"{API}/bot{self.bot_token}/sendMessage", json=body)
            res.raise_for_status()
        return True

    def test(self) -> tuple[bool, str]:
        return test_send(self, "Telegram delivered the test message.")
