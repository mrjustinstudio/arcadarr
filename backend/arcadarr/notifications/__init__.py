"""Notification channel registry + dispatch.

``services.notifications.emit`` calls into ``dispatch`` which fans
each event out to every configured channel that has the event
enabled. Failures are isolated per channel.
"""

from __future__ import annotations

from typing import Any

from . import (
    apprise,
    custom_script,
    gotify,
    join,
    mailgun,
    notifiarr,
    prowl,
    pushbullet,
    pushcut,
    pushsafer,
    sendgrid,
    signal_cli,
    simplepush,
    telegram,
)
from .base import KNOWN_EVENTS, NotificationChannel, is_event_enabled
from .discord import DiscordChannel
from .ntfy import NtfyChannel
from .pushover import PushoverChannel
from .slack import SlackChannel
from .smtp import SMTPChannel
from .webhook import WebhookChannel

CHANNEL_CLASSES: list[type] = [
    DiscordChannel,
    NtfyChannel,
    PushoverChannel,
    SlackChannel,
    WebhookChannel,
    SMTPChannel,
    telegram.TelegramChannel,
    gotify.GotifyChannel,
    apprise.AppriseChannel,
    pushbullet.PushbulletChannel,
    signal_cli.SignalChannel,
    notifiarr.NotifiarrChannel,
    join.JoinChannel,
    prowl.ProwlChannel,
    pushcut.PushcutChannel,
    pushsafer.PushsaferChannel,
    simplepush.SimplepushChannel,
    mailgun.MailgunChannel,
    sendgrid.SendGridChannel,
    custom_script.CustomScriptChannel,
]

CHANNELS: dict[str, type] = {cls.name: cls for cls in CHANNEL_CLASSES}

# Settings keys of the channels that declare their own (newer, self-contained
# modules list SETTINGS_KEYS / SECRET_SETTINGS); api.settings adds them to its
# allowlist and masks the secrets.
_SELF_DESCRIBING = (
    apprise,
    custom_script,
    gotify,
    join,
    mailgun,
    notifiarr,
    prowl,
    pushbullet,
    pushcut,
    pushsafer,
    sendgrid,
    signal_cli,
    simplepush,
    telegram,
)
SETTINGS_KEYS: frozenset[str] = frozenset(k for m in _SELF_DESCRIBING for k in m.SETTINGS_KEYS)
SECRET_SETTINGS: frozenset[str] = frozenset(k for m in _SELF_DESCRIBING for k in m.SECRET_SETTINGS)


def configured_channels() -> list[NotificationChannel]:
    out: list[NotificationChannel] = []
    for cls in CHANNEL_CLASSES:
        try:
            inst = cls.from_config()
        except Exception:
            inst = None
        if inst is not None:
            out.append(inst)
    return out


def dispatch(event: str, ctx: dict[str, Any]) -> dict[str, bool]:
    """Send ``event`` to every configured channel that has it enabled.

    Returns a ``{channel_name: ok}`` map for telemetry / tests. Each
    channel send is wrapped in try/except so a broken integration can't
    take the others down.
    """
    results: dict[str, bool] = {}
    for channel in configured_channels():
        if not is_event_enabled(channel.name, event):
            continue
        try:
            ok = bool(channel.send(event, ctx))
        except Exception:
            ok = False
        results[channel.name] = ok
    return results


__all__ = [
    "CHANNELS",
    "CHANNEL_CLASSES",
    "KNOWN_EVENTS",
    "NotificationChannel",
    "configured_channels",
    "dispatch",
]
