"""Stage 3: Cutoff Unmet and Search All under Wanted, the grabbed /
upgraded / health_issue / update_available events, per-channel event
switches, and the per-user data folder for pip installs."""

from __future__ import annotations

import time

import pytest

from arcadarr.models import Edition, QualityProfile


def _game(client, title, monitored=True):
    return client.post(
        "/api/games", json={"title": title, "platform_slug": "snes", "monitored": monitored}
    ).json()


def _edition(session, game_id, score):
    session.add(Edition(game_id=game_id, file_path=f"/r/{game_id}.sfc", region="USA", quality_score=score))
    session.commit()


def _set_cutoff(session, cutoff):
    from sqlalchemy import select

    for p in session.scalars(select(QualityProfile)).all():
        p.cutoff = cutoff
    session.commit()


# ---------- Cutoff Unmet ----------


def test_cutoff_unmet_lists_monitored_games_below_cutoff(client, session):
    _set_cutoff(session, 80)
    low = _game(client, "Low Score")
    high = _game(client, "High Score")
    off = _game(client, "Unmonitored Low", monitored=False)
    _game(client, "Missing")  # no edition: Missing, not Cutoff Unmet
    _edition(session, low["id"], 40)
    _edition(session, high["id"], 90)
    _edition(session, off["id"], 10)

    rows = client.get("/api/wanted/cutoff").json()
    assert [(r["title"], r["best_score"], r["cutoff"]) for r in rows] == [("Low Score", 40, 80)]


def test_cutoff_unmet_empty_when_cutoff_is_zero(client, session):
    _set_cutoff(session, 0)
    g = _game(client, "Any")
    _edition(session, g["id"], 1)
    assert client.get("/api/wanted/cutoff").json() == []


# ---------- Search All ----------


@pytest.fixture
def fake_sweep(monkeypatch):
    from arcadarr.api import wanted
    from arcadarr.services import grab_sweep

    calls = []

    def run(**kw):
        calls.append(kw)
        return {"considered": len(kw["game_ids"]), "grabbed": 0, "no_release": 0, "skipped_no_client": 0}

    monkeypatch.setattr(grab_sweep, "run_grab_sweep", run)
    yield calls
    wanted._search_state["running"] = False


def _wait(calls, n=1):
    for _ in range(100):
        if len(calls) >= n:
            return
        time.sleep(0.02)
    raise AssertionError("search never ran")


def test_search_all_missing_queues_every_missing_game(client, fake_sweep):
    a = _game(client, "A")
    b = _game(client, "B")
    _game(client, "Off", monitored=False)
    res = client.post("/api/wanted/search-all", json={"kind": "missing"})
    assert res.status_code == 202 and res.json() == {"queued": 2}
    _wait(fake_sweep)
    assert sorted(fake_sweep[0]["game_ids"]) == sorted([a["id"], b["id"]])
    assert fake_sweep[0]["pacing_seconds"] == 1.0


def test_search_all_cutoff_and_selected_ids(client, session, fake_sweep):
    _set_cutoff(session, 80)
    low = _game(client, "Low")
    _edition(session, low["id"], 10)
    _game(client, "Missing")
    assert client.post("/api/wanted/search-all", json={"kind": "cutoff"}).json() == {"queued": 1}
    _wait(fake_sweep)
    assert fake_sweep[0]["game_ids"] == [low["id"]]
    for _ in range(100):
        if not client.get("/api/wanted/search-all").json()["running"]:
            break
        time.sleep(0.02)
    assert client.post("/api/wanted/search-all", json={"ids": [7, 7, 9]}).json() == {"queued": 2}
    _wait(fake_sweep, 2)
    assert fake_sweep[1]["game_ids"] == [7, 9]


def test_search_all_nothing_to_search(client, fake_sweep):
    assert client.post("/api/wanted/search-all", json={"kind": "cutoff"}).json() == {"queued": 0}


def test_search_all_refuses_while_running(client):
    from arcadarr.api import wanted

    _game(client, "A")
    wanted._search_state["running"] = True
    try:
        assert client.post("/api/wanted/search-all", json={}).status_code == 409
    finally:
        wanted._search_state["running"] = False


# ---------- events ----------


def test_new_events_have_titles_and_text():
    from arcadarr.notifications.base import KNOWN_EVENTS, event_title, render_default_text

    for ev in ("grabbed", "upgraded", "health_issue", "update_available"):
        assert ev in KNOWN_EVENTS
        assert not event_title(ev).startswith("Arcadarr: ")
    assert "Super Game" in render_default_text(
        "grabbed", {"title": "Super Game", "release": "r", "indexer": "i"}
    )
    assert "40 → 90" in render_default_text("upgraded", {"title": "X", "old_score": 40, "quality_score": 90})
    assert "1.2.0" in render_default_text("update_available", {"latest": "v1.2.0", "url": "https://e.test"})


def test_event_switches_are_writable_and_respected(client, monkeypatch):
    from arcadarr.notifications.base import is_event_enabled

    res = client.put("/api/settings", json={"values": {"notifications.discord.events.grabbed": "false"}})
    assert res.status_code == 200
    assert is_event_enabled("discord", "grabbed") is False
    assert is_event_enabled("discord", "upgraded") is True


def test_grab_sweep_sends_grabbed(client, monkeypatch):
    from arcadarr import download
    from arcadarr.indexers.prowlarr import Release
    from arcadarr.services import grab_sweep, indexer_registry, notifications

    sent = []
    monkeypatch.setattr(notifications, "emit", lambda event, **ctx: sent.append((event, ctx)))

    class Client:
        name = "qbittorrent"

        def add(self, url):
            return "abc123"

    monkeypatch.setattr(download, "get_active_client", lambda: Client())
    g = _game(client, "Grab Me")
    release = Release(
        indexer="Test",
        title="Grab Me (USA)",
        download_url="magnet:?xt=urn:btih:abc123",
        info_hash="abc123",
        size_bytes=1024,
        seeders=5,
        publish_date=None,
        categories=[],
    )
    monkeypatch.setattr(indexer_registry, "search_all", lambda *a, **k: [release])
    monkeypatch.setattr(grab_sweep, "pick_release", lambda releases, profile: releases[0])
    monkeypatch.setattr(grab_sweep, "_resolve_profile", lambda s, game: QualityProfile(name="x", cutoff=0))

    summary = grab_sweep.run_grab_sweep(cap=1, pacing_seconds=0, game_ids=[g["id"]])
    assert summary["grabbed"] == 1
    grabbed = [ctx for ev, ctx in sent if ev == "grabbed"]
    assert grabbed and grabbed[0]["title"] == "Grab Me" and grabbed[0]["indexer"] == "Test"


# ---------- per-user data folder ----------


def test_default_data_dir_prefers_existing_dot_data(tmp_path, monkeypatch):
    from arcadarr import config

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(config, "data_dir_source", "env")
    fresh = config.default_data_dir()
    assert config.data_dir_source == "user"
    assert fresh == config.user_data_dir()

    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "arcadarr.db").write_bytes(b"")
    assert config.default_data_dir() == config.LEGACY_DATA_DIR
    assert config.data_dir_source == "legacy"


@pytest.mark.parametrize(
    ("platform", "expected"),
    [
        ("linux", ("xdg", "arcadarr")),
        ("win32", ("local", "Arcadarr")),
        ("darwin", ("Application Support", "Arcadarr")),
    ],
)
def test_user_data_dir_per_platform(tmp_path, monkeypatch, platform, expected):
    from arcadarr import config

    monkeypatch.setattr(config.sys, "platform", platform)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    path = config.user_data_dir()
    assert path.name == expected[1]
    assert expected[0] in str(path)


def test_env_var_wins(tmp_path, monkeypatch):
    from arcadarr import config

    monkeypatch.setenv("ARCADARR_DATA_DIR", str(tmp_path / "mine"))
    assert config.Settings().data_dir == tmp_path / "mine"


def test_legacy_folder_shows_a_notice_in_health(client, monkeypatch):
    from arcadarr import config
    from arcadarr.services import health_checks

    monkeypatch.setattr(config, "data_dir_source", "legacy")
    checks = {c["id"]: c for c in health_checks.run(live=False)}
    assert checks["data_folder_location"]["status"] == "info"
    assert "ARCADARR_DATA_DIR" in checks["data_folder_location"]["message"]
