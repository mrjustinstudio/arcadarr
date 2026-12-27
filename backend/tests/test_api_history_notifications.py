"""/api/history listing + /api/notifications endpoints."""

from __future__ import annotations

from arcadarr import runtime_config


# ---------- history ----------


def test_history_empty_when_no_grabs(client):
    assert client.get("/api/history").json() == []


def test_history_returns_grabs_with_titles(client):
    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()

    from arcadarr.db import SessionLocal
    from arcadarr.models import Grab, GrabStatus

    with SessionLocal() as s:
        s.add(Grab(
            game_id=g["id"], indexer_name="prowlarr/test",
            release_title="Mario (USA).zip", release_url="magnet:abc",
            info_hash="abc", size_bytes=1024, status=GrabStatus.IMPORTED,
        ))
        s.commit()

    body = client.get("/api/history").json()
    assert len(body) == 1
    assert body[0]["game_title"] == "Mario"
    assert body[0]["indexer_name"] == "prowlarr/test"
    assert body[0]["status"] == "imported"


def test_history_filters_by_game(client):
    a = client.post("/api/games", json={"title": "A", "platform_slug": "n64"}).json()
    b = client.post("/api/games", json={"title": "B", "platform_slug": "n64"}).json()

    from arcadarr.db import SessionLocal
    from arcadarr.models import Grab, GrabStatus

    with SessionLocal() as s:
        s.add(Grab(game_id=a["id"], indexer_name="i", release_title="t", release_url="u",
                   info_hash="ha", size_bytes=1, status=GrabStatus.GRABBED))
        s.add(Grab(game_id=b["id"], indexer_name="i", release_title="t", release_url="u",
                   info_hash="hb", size_bytes=1, status=GrabStatus.GRABBED))
        s.commit()

    body = client.get(f"/api/history?game_id={a['id']}").json()
    assert len(body) == 1
    assert body[0]["game_id"] == a["id"]


def test_history_filters_by_status(client):
    g = client.post("/api/games", json={"title": "X", "platform_slug": "n64"}).json()

    from arcadarr.db import SessionLocal
    from arcadarr.models import Grab, GrabStatus

    with SessionLocal() as s:
        s.add(Grab(game_id=g["id"], indexer_name="i", release_title="t", release_url="u",
                   info_hash="h1", size_bytes=1, status=GrabStatus.IMPORTED))
        s.add(Grab(game_id=g["id"], indexer_name="i", release_title="t2", release_url="u",
                   info_hash="h2", size_bytes=1, status=GrabStatus.FAILED,
                   failure_reason="bad night"))
        s.commit()

    body = client.get("/api/history?status=failed").json()
    assert len(body) == 1
    assert body[0]["failure_reason"] == "bad night"


# ---------- notifications API ----------


def test_list_notifications_default_unconfigured(client):
    rows = client.get("/api/notifications").json()
    names = {r["name"] for r in rows}
    assert {"discord", "ntfy", "pushover", "slack", "webhook", "smtp", "telegram", "custom_script"} <= names
    assert all(r["configured"] is False for r in rows)


def test_list_notifications_marks_configured_after_setup(client):
    runtime_config.set_value("notifications.discord.webhook_url", "https://discord/x")
    rows = client.get("/api/notifications").json()
    discord = next(r for r in rows if r["name"] == "discord")
    assert discord["configured"] is True


def test_test_notification_unconfigured(client):
    res = client.post("/api/notifications/test/discord").json()
    assert res["ok"] is False
    assert "not configured" in res["message"]


def test_test_notification_unknown_channel_404(client):
    assert client.post("/api/notifications/test/zzz").status_code == 404


def test_test_notification_calls_underlying(client, monkeypatch):
    runtime_config.set_value("notifications.discord.webhook_url", "https://discord/x")

    from arcadarr.notifications.discord import DiscordChannel
    monkeypatch.setattr(DiscordChannel, "test", lambda self: (True, "Sent."))

    res = client.post("/api/notifications/test/discord").json()
    assert res["ok"] is True
    assert "Sent" in res["message"]
