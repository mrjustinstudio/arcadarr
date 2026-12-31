"""Notification channel Protocol + shared types.

Every channel implements ``from_config`` (returns ``None`` when the
operator hasn't filled in credentials), ``send(event, ctx)`` (returns
``True`` on success), and ``test()`` (used by the Settings UI's
"Send test notification" button).

Per-event filtering lives in the channel. The ``events`` set on each
configured channel is read from ``runtime_config`` — by default every
channel listens for every event. Operators can narrow this by setting
``notifications.<channel>.events.<event>`` to ``false`` for noise they
don't want.

The fan-out caller (``services.notifications.emit``) catches all
exceptions per channel so one broken integration can't block another.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from ..services import reach
from ..words import tr

KNOWN_EVENTS: tuple[str, ...] = (
    "grabbed",
    "imported",
    "upgraded",
    "import_failed",
    "grab_failed",
    "discovered",
    "test",
    "library_audit_alert",
    "bad_dump_detected",
    "health_issue",
    "update_available",
)


def render_default_text(event: str, ctx: dict[str, Any]) -> str:
    """Render a one-line plain-text summary used as a fallback by every
    channel. Channels that have a richer format (Discord embeds, Slack
    blocks) override this."""
    if event == "grabbed":
        return f"Grabbed: {ctx.get('title', '?')} — {ctx.get('release', '?')} from {ctx.get('indexer', '?')}"
    if event == "imported":
        return f"Imported: {ctx.get('title', '?')} ({ctx.get('region', '?')})"
    if event == "upgraded":
        return (
            f"Upgraded: {ctx.get('title', '?')} "
            f"(score {ctx.get('old_score', '?')} → {ctx.get('quality_score', '?')})"
        )
    if event == "health_issue":
        return f"Health issue: {ctx.get('title', '?')} — {ctx.get('reason', '?')}"
    if event == "update_available":
        version = str(ctx.get("latest") or "?").lstrip("v")
        return f"Arcadarr {version} is available: {ctx.get('url', '')}".rstrip(": ")
    if event == "import_failed":
        return f"Import failed: {ctx.get('title', '?')} — {ctx.get('reason', 'unknown')}"
    if event == "grab_failed":
        return f"Grab failed: {ctx.get('title', '?')} — {ctx.get('reason', 'unknown')}"
    if event == "discovered":
        return f"Discovered: {ctx.get('title', '?')} for {ctx.get('platform', '?')}"
    if event == "bad_dump_detected":
        return f"Bad dump detected: {ctx.get('title', '?')} — verification flagged"
    if event == "library_audit_alert":
        return f"Library audit: {ctx.get('summary', '?')}"
    if event == "test":
        return "Test notification from Arcadarr."
    return f"{event}: {ctx}"


def is_event_enabled(channel_name: str, event: str) -> bool:
    """Look up ``notifications.<channel>.events.<event>`` in runtime
    config. Defaults to ``True`` when unset."""
    from .. import runtime_config

    raw = runtime_config.get_with_fallback(f"notifications.{channel_name}.events.{event}")
    if raw is None:
        return True
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


@runtime_checkable
class NotificationChannel(Protocol):
    name: str

    @classmethod
    def from_config(cls) -> NotificationChannel | None: ...

    def send(self, event: str, ctx: dict[str, Any]) -> bool: ...

    def test(self) -> tuple[bool, str]: ...


EVENT_TITLES: dict[str, str] = {
    "grabbed": "Game grabbed",
    "imported": "Game imported",
    "upgraded": "Game upgraded",
    "health_issue": "Health issue",
    "update_available": "Update available",
    "import_failed": "Import failed",
    "grab_failed": "Grab failed",
    "discovered": "New game discovered",
    "test": "Arcadarr test",
    "library_audit_alert": "Library audit",
    "bad_dump_detected": "Bad dump detected",
}

# Events that mean something went wrong; channels with a priority or
# urgency send these louder.
PROBLEM_EVENTS: frozenset[str] = frozenset(
    {"import_failed", "grab_failed", "bad_dump_detected", "health_issue"}
)


def event_title(event: str) -> str:
    """Short title for a notification ("Game imported")."""
    return EVENT_TITLES.get(event, f"Arcadarr: {event}")


def test_send(channel: Any, ok_message: str) -> tuple[bool, str]:
    """Send the "test" event through ``channel`` for its Settings button."""
    import httpx

    try:
        channel.send("test", {"title": "Arcadarr", "message": "Test from Settings."})
        return True, ok_message
    except httpx.HTTPStatusError as e:
        return False, tr(
            "HTTP {status_code}: {value}", status_code=e.response.status_code, value=e.response.text[:200]
        )
    except reach.SEND_ERRORS as e:
        return False, tr("Network error: {e}", e=e)
    except Exception as e:
        return False, tr("Error: {e}", e=e)
