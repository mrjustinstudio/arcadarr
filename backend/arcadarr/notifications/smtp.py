"""SMTP / email channel.

Configurable host + port + STARTTLS + auth + from/to addresses. We
build a minimal multipart email with a plain-text body. Tests use a
``_send_callable`` injection point so we don't open real sockets in
unit tests."""

from __future__ import annotations

import smtplib
import ssl
from collections.abc import Callable
from email.message import EmailMessage
from typing import Any

from .. import runtime_config
from ..words import tr
from .base import render_default_text

HOST_KEY = "notifications.smtp.host"
PORT_KEY = "notifications.smtp.port"
USER_KEY = "notifications.smtp.username"
PASS_KEY = "notifications.smtp.password"
FROM_KEY = "notifications.smtp.from_addr"
TO_KEY = "notifications.smtp.to_addr"
TLS_KEY = "notifications.smtp.use_starttls"


class SMTPChannel:
    name = "smtp"

    def __init__(
        self,
        host: str,
        port: int,
        from_addr: str,
        to_addr: str,
        *,
        username: str | None = None,
        password: str | None = None,
        use_starttls: bool = True,
        timeout: float = 15.0,
        send_callable: Callable | None = None,
    ):
        self.host = host
        self.port = port
        self.from_addr = from_addr
        self.to_addr = to_addr
        self.username = username
        self.password = password
        self.use_starttls = use_starttls
        self._timeout = timeout
        self._send_callable = send_callable

    @classmethod
    def from_config(cls) -> SMTPChannel | None:
        host = runtime_config.get_with_fallback(HOST_KEY)
        from_addr = runtime_config.get_with_fallback(FROM_KEY)
        to_addr = runtime_config.get_with_fallback(TO_KEY)
        if not host or not from_addr or not to_addr:
            return None
        port_raw = runtime_config.get_with_fallback(PORT_KEY)
        try:
            port = int(port_raw) if port_raw else 587
        except (TypeError, ValueError):
            port = 587
        starttls_raw = runtime_config.get_with_fallback(TLS_KEY)
        if starttls_raw is None:
            starttls = True
        elif isinstance(starttls_raw, bool):
            starttls = starttls_raw
        else:
            starttls = str(starttls_raw).strip().lower() in {"1", "true", "yes", "on"}
        username = runtime_config.get_with_fallback(USER_KEY)
        password = runtime_config.get_with_fallback(PASS_KEY)
        return cls(
            host=str(host),
            port=port,
            from_addr=str(from_addr),
            to_addr=str(to_addr),
            username=str(username) if username else None,
            password=str(password) if password else None,
            use_starttls=starttls,
        )

    def _deliver(self, msg: EmailMessage) -> None:
        if self._send_callable is not None:
            self._send_callable(msg)
            return
        with smtplib.SMTP(self.host, self.port, timeout=self._timeout) as s:
            if self.use_starttls:
                s.starttls(context=ssl.create_default_context())
            if self.username and self.password:
                s.login(self.username, self.password)
            s.send_message(msg)

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        msg = EmailMessage()
        title = ctx.get("title") or f"Arcadarr · {event}"
        msg["Subject"] = f"[Arcadarr] {title}"
        msg["From"] = self.from_addr
        msg["To"] = self.to_addr
        body = render_default_text(event, ctx) + "\n\n"
        body += "\n".join(f"{k}: {v}" for k, v in ctx.items() if v is not None)
        msg.set_content(body)
        self._deliver(msg)
        return True

    def test(self) -> tuple[bool, str]:
        try:
            self.send("test", {"title": "Arcadarr", "message": "Test from Settings."})
            return True, tr("Sent test email to {to_addr}.", to_addr=self.to_addr)
        except Exception as e:
            return False, tr("SMTP error: {e}", e=e)
