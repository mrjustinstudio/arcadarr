"""Search back-off: every wanted game gets its turn, empty searches wait longer."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from arcadarr import runtime_config
from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer
from arcadarr.services import grab_sweep, indexer_registry, search_backoff


class _G:
    def __init__(self, last=None, misses=0):
        self.last_searched_at = last
        self.search_misses = misses


@pytest.fixture(autouse=True)
def reset_registry():
    indexer_registry.clear_cache()
    yield
    indexer_registry.clear_cache()


def test_wait_grows_with_each_miss_and_is_capped(client):
    assert [search_backoff.wait_hours(m) for m in range(8)] == [0, 1, 3, 6, 12, 24, 24, 24]
    assert search_backoff.wait_hours(5, cap=6) == 6
    assert search_backoff.wait_hours(3, cap=0) == 0


def test_setting_caps_the_wait(client):
    runtime_config.set_value(search_backoff.SETTING_KEY, "3")
    assert search_backoff.wait_hours(9) == 3
    runtime_config.set_value(search_backoff.SETTING_KEY, "0")
    assert search_backoff.wait_hours(9) == 0


def test_pick_due_puts_never_searched_first_then_oldest(client):
    now = datetime(2026, 12, 10, 12, 0)
    fresh = _G()
    old = _G(last=now - timedelta(hours=30), misses=5)
    older = _G(last=now - timedelta(hours=40), misses=5)
    waiting = _G(last=now - timedelta(minutes=30), misses=1)
    picked = search_backoff.pick_due([old, waiting, older, fresh], 10, now)
    assert picked == [fresh, older, old]
    assert search_backoff.pick_due([old, older, fresh], 2, now) == [fresh, older]


def test_record_and_reset(client):
    now = datetime(2026, 12, 10, 12, 0)
    g = _G()
    search_backoff.record(g, False, now)
    search_backoff.record(g, False, now)
    assert (g.last_searched_at, g.search_misses) == (now, 2)
    search_backoff.record(g, None, now)
    assert g.search_misses == 2
    search_backoff.record(g, True, now)
    assert g.search_misses == 0
    search_backoff.reset(g)
    assert g.last_searched_at is None


def _prowlarr(monkeypatch, results=None):
    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")
    queries = []

    def fake_get(self, path, params=None):
        queries.append((params or {}).get("query"))
        return results or []

    monkeypatch.setattr(ProwlarrIndexer, "_get", fake_get)
    return queries


def test_sweep_does_not_starve_later_games(client, monkeypatch):
    """The first games coming up empty no longer block every game after them."""
    queries = _prowlarr(monkeypatch)
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    titles = [f"Game {n}" for n in range(1, 8)]
    for t in titles:
        client.post("/api/games", json={"title": t, "platform_slug": "n64"})

    first = grab_sweep.run_grab_sweep(cap=5, pacing_seconds=0)
    assert first["considered"] == 5 and first["no_release"] == 5
    assert [q for q in queries if q] == titles[:5]

    queries.clear()
    second = grab_sweep.run_grab_sweep(cap=5, pacing_seconds=0)
    # Games 1-5 wait an hour after their first miss; 6 and 7 get their turn.
    assert second["considered"] == 2
    assert [q for q in queries if q] == titles[5:]

    queries.clear()
    assert grab_sweep.run_grab_sweep(cap=5, pacing_seconds=0)["considered"] == 0
    assert queries == []


def test_failed_grab_waits_for_its_retry_time(client, monkeypatch):
    from arcadarr.db import SessionLocal
    from arcadarr.models import Game, Grab, GrabStatus, _utcnow

    _prowlarr(monkeypatch)
    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    with SessionLocal() as s:
        s.add(Grab(game_id=g["id"], indexer_name="t", release_title="Mario (USA)",
                   release_url="http://x", status=GrabStatus.FAILED,
                   failure_reason="refused", retry_after_at=_utcnow() + timedelta(minutes=10)))
        s.commit()
    assert grab_sweep.run_grab_sweep(pacing_seconds=0)["considered"] == 0

    with SessionLocal() as s:
        grab = s.query(Grab).one()
        grab.retry_after_at = _utcnow() - timedelta(seconds=1)
        s.commit()
    assert grab_sweep.run_grab_sweep(pacing_seconds=0)["considered"] == 1
    with SessionLocal() as s:
        game = s.get(Game, g["id"])
        assert game.last_searched_at is not None
        assert game.search_misses == 1
