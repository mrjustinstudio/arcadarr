"""Per-channel send + test paths. HTTP layer mocked; SMTP uses an
injected callable so no socket is opened."""

from __future__ import annotations

import pytest

from arcadarr import notifications, runtime_config
from arcadarr.notifications.discord import DiscordChannel
from arcadarr.notifications.ntfy import NtfyChannel
from arcadarr.notifications.pushover import PushoverChannel
from arcadarr.notifications.slack import SlackChannel
from arcadarr.notifications.smtp import SMTPChannel
from arcadarr.notifications.webhook import WebhookChannel


# ---------- registry ----------


def test_channel_registry_lists_six():
    assert {"discord", "ntfy", "pushover", "slack", "webhook", "smtp"} <= set(notifications.CHANNELS)


def test_no_channels_configured_by_default():
    assert notifications.configured_channels() == []


# ---------- Discord ----------


def test_discord_from_config_requires_url():
    assert DiscordChannel.from_config() is None
    runtime_config.set_value("notifications.discord.webhook_url", "https://discord/x")
    assert DiscordChannel.from_config() is not None


def test_discord_send_posts_embed(monkeypatch):
    runtime_config.set_value("notifications.discord.webhook_url", "https://discord/x")
    ch = DiscordChannel.from_config()

    captured = {}

    class FakeRes:
        def raise_for_status(self): pass

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, json=None):
            captured["url"] = url
            captured["body"] = json
            return FakeRes()

    import httpx
    monkeypatch.setattr(httpx, "Client", FakeClient)

    ok = ch.send("imported", {"title": "Mario", "region": "USA"})
    assert ok is True
    assert captured["url"] == "https://discord/x"
    assert "embeds" in captured["body"]
    assert captured["body"]["embeds"][0]["title"] == "Mario"


# ---------- ntfy ----------


def test_ntfy_send_uses_high_priority_for_failures(monkeypatch):
    runtime_config.set_value("notifications.ntfy.topic_url", "https://ntfy/topic")
    ch = NtfyChannel.from_config()

    captured = {}

    class FakeRes:
        def raise_for_status(self): pass

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, content=None, headers=None):
            captured["headers"] = headers
            return FakeRes()

    import httpx
    monkeypatch.setattr(httpx, "Client", FakeClient)
    ch.send("import_failed", {"title": "X", "reason": "boom"})
    assert captured["headers"]["Priority"] == "high"


def test_ntfy_attaches_bearer_when_token_set(monkeypatch):
    runtime_config.set_value("notifications.ntfy.topic_url", "https://ntfy/topic")
    runtime_config.set_value("notifications.ntfy.token", "secret-token")
    ch = NtfyChannel.from_config()

    captured = {}

    class FakeRes:
        def raise_for_status(self): pass

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, content=None, headers=None):
            captured["headers"] = headers
            return FakeRes()

    import httpx
    monkeypatch.setattr(httpx, "Client", FakeClient)
    ch.send("test", {"title": "T"})
    assert captured["headers"]["Authorization"] == "Bearer secret-token"


# ---------- Pushover ----------


def test_pushover_requires_both_keys():
    runtime_config.set_value("notifications.pushover.app_token", "t")
    assert PushoverChannel.from_config() is None
    runtime_config.set_value("notifications.pushover.user_key", "u")
    assert PushoverChannel.from_config() is not None


def test_pushover_send_form_body(monkeypatch):
    runtime_config.set_value("notifications.pushover.app_token", "t")
    runtime_config.set_value("notifications.pushover.user_key", "u")
    ch = PushoverChannel.from_config()

    captured = {}

    class FakeRes:
        def raise_for_status(self): pass

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, data=None):
            captured["data"] = data
            return FakeRes()

    import httpx
    monkeypatch.setattr(httpx, "Client", FakeClient)
    ch.send("imported", {"title": "Mario"})
    assert captured["data"]["token"] == "t"
    assert captured["data"]["user"] == "u"
    assert captured["data"]["priority"] == 0


# ---------- Slack ----------


def test_slack_send_posts_blocks(monkeypatch):
    runtime_config.set_value("notifications.slack.webhook_url", "https://slack/x")
    ch = SlackChannel.from_config()

    captured = {}

    class FakeRes:
        def raise_for_status(self): pass

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, json=None):
            captured["body"] = json
            return FakeRes()

    import httpx
    monkeypatch.setattr(httpx, "Client", FakeClient)
    ch.send("imported", {"title": "Mario"})
    assert "blocks" in captured["body"]
    assert "fallback" not in captured["body"] or captured["body"]["text"]


# ---------- generic webhook ----------


def test_webhook_send_includes_event_and_context(monkeypatch):
    runtime_config.set_value("notifications.webhook.url", "https://hooks/x")
    runtime_config.set_value("notifications.webhook.auth_header", "Bearer abc")
    ch = WebhookChannel.from_config()

    captured = {}

    class FakeRes:
        def raise_for_status(self): pass

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, json=None, headers=None):
            captured["url"] = url
            captured["body"] = json
            captured["headers"] = headers
            return FakeRes()

    import httpx
    monkeypatch.setattr(httpx, "Client", FakeClient)
    ch.send("imported", {"title": "Mario"})
    assert captured["body"] == {"event": "imported", "context": {"title": "Mario"}}
    assert captured["headers"]["Authorization"] == "Bearer abc"


# ---------- SMTP ----------


def test_smtp_send_via_injected_callable():
    captured = {}

    def fake_send(msg):
        captured["msg"] = msg

    ch = SMTPChannel(
        host="smtp.test", port=587,
        from_addr="me@test", to_addr="you@test",
        send_callable=fake_send,
    )
    ok = ch.send("imported", {"title": "Mario", "region": "USA"})
    assert ok is True
    msg = captured["msg"]
    assert msg["From"] == "me@test"
    assert msg["To"] == "you@test"
    assert "Imported" in msg["Subject"] or "Mario" in msg["Subject"]


def test_smtp_from_config_fields():
    runtime_config.set_value("notifications.smtp.host", "smtp.test")
    runtime_config.set_value("notifications.smtp.from_addr", "me@test")
    runtime_config.set_value("notifications.smtp.to_addr", "you@test")
    runtime_config.set_value("notifications.smtp.port", "465")
    runtime_config.set_value("notifications.smtp.use_starttls", "false")
    ch = SMTPChannel.from_config()
    assert ch is not None
    assert ch.port == 465
    assert ch.use_starttls is False


# ---------- dispatch / fan-out ----------


def test_dispatch_skips_disabled_events(monkeypatch):
    runtime_config.set_value("notifications.discord.webhook_url", "https://discord/x")
    runtime_config.set_value("notifications.discord.events.imported", "false")
    monkeypatch.setattr(DiscordChannel, "send", lambda self, e, c: pytest.fail("should not send"))
    results = notifications.dispatch("imported", {"title": "X"})
    assert results == {}


def test_dispatch_isolates_per_channel_failures(monkeypatch):
    runtime_config.set_value("notifications.discord.webhook_url", "https://discord/x")
    runtime_config.set_value("notifications.slack.webhook_url", "https://slack/x")

    monkeypatch.setattr(DiscordChannel, "send", lambda self, e, c: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(SlackChannel, "send", lambda self, e, c: True)

    results = notifications.dispatch("test", {"title": "Hi"})
    assert results["discord"] is False
    assert results["slack"] is True
