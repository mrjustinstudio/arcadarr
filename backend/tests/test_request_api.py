"""The pieces a request app (Requestarr) uses: search candidates marked
with the library's copy, one-game lookup by id, and "search this game
now"."""

from __future__ import annotations

from datetime import timedelta

from arcadarr import metadata as md
from arcadarr.metadata.base import GameCandidate


class _Provider:
    name = "igdb"

    def __init__(self, results, by_id=None, fail=False):
        self._results = results
        self._by_id = by_id or {}
        self._fail = fail

    def search(self, query, platform_slug=None):
        return [c for c in self._results if platform_slug in (None, c.platform_slug)]

    def fetch(self, provider_id):
        if self._fail:
            raise RuntimeError("upstream down")
        return self._by_id.get(provider_id)


MARIO_N64 = GameCandidate(provider="igdb", provider_id="1074", title="Super Mario 64", platform_slug="n64")
MARIO_DS = GameCandidate(provider="igdb", provider_id="1074", title="Super Mario 64", platform_slug="nds")
ZELDA = GameCandidate(provider="igdb", provider_id="1029", title="Ocarina of Time", platform_slug="n64")


def _stub(monkeypatch, provider):
    monkeypatch.setattr(md, "configured_providers", lambda: [provider])
    monkeypatch.setattr(md, "get_provider", lambda name: provider if name == "igdb" else None)


def test_search_marks_candidates_the_library_has(client, monkeypatch):
    _stub(monkeypatch, _Provider([MARIO_N64, MARIO_DS, ZELDA]))
    game = client.post("/api/games", json={"title": "Super Mario 64", "platform_slug": "n64"}).json()
    body = client.get("/api/search?q=mario").json()
    by_key = {(c["title"], c["platform_slug"]): c for c in body["candidates"]}
    n64 = by_key[("Super Mario 64", "n64")]
    assert n64["game_id"] == game["id"]
    assert n64["game_status"] == "wanted"
    assert n64["game_monitored"] is True
    # Same game, other platform: not in the library.
    assert by_key[("Super Mario 64", "nds")]["game_id"] is None


def test_lookup_by_provider_id_and_platform(client, monkeypatch):
    _stub(monkeypatch, _Provider([], {"1074": MARIO_N64}))
    r = client.get("/api/metadata/lookup?provider=igdb&provider_id=1074&platform=nds")
    assert r.status_code == 200
    assert r.json()["title"] == "Super Mario 64"
    assert r.json()["platform_slug"] == "nds"
    assert r.json()["game_id"] is None

    game = client.post("/api/games", json={"title": "Super Mario 64", "platform_slug": "n64"}).json()
    r = client.get("/api/metadata/lookup?provider=igdb&provider_id=1074")
    assert r.json()["platform_slug"] == "n64"
    assert r.json()["game_id"] == game["id"]


def test_lookup_misses(client, monkeypatch):
    _stub(monkeypatch, _Provider([], {}))
    assert client.get("/api/metadata/lookup?provider=igdb&provider_id=9").status_code == 404
    assert client.get("/api/metadata/lookup?provider=nobody&provider_id=9").status_code == 404
    _stub(monkeypatch, _Provider([], fail=True))
    assert client.get("/api/metadata/lookup?provider=igdb&provider_id=9").status_code == 502


def test_search_now_runs_one_game(client, monkeypatch):
    from arcadarr.services import grab_sweep

    calls = []
    monkeypatch.setattr(grab_sweep, "run_grab_sweep", lambda **kw: calls.append(kw))
    game = client.post("/api/games", json={"title": "Super Mario 64", "platform_slug": "n64"}).json()
    r = client.post(f"/api/games/{game['id']}/search")
    assert r.status_code == 202
    assert calls == [{"cap": 1, "pacing_seconds": 0, "game_ids": [game["id"]]}]

    assert client.post("/api/games/99999/search").status_code == 404
    client.patch(f"/api/games/{game['id']}", json={"monitored": False})
    assert client.post(f"/api/games/{game['id']}/search").status_code == 409


def test_only_these_games_skip_the_back_off(client):
    from arcadarr.db import SessionLocal
    from arcadarr.models import Game, _utcnow
    from arcadarr.services.grab_sweep import _eligible_games

    a = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    b = client.post("/api/games", json={"title": "Zelda", "platform_slug": "n64"}).json()
    with SessionLocal() as s:
        for gid in (a["id"], b["id"]):
            g = s.get(Game, gid)
            # Searched a moment ago and missed: the back-off says wait.
            g.last_searched_at = _utcnow() - timedelta(minutes=1)
            g.search_misses = 5
        s.commit()
        assert {g.id for g in _eligible_games(s, cap=5)} == set()
        assert [g.id for g in _eligible_games(s, cap=5, only=[b["id"]])] == [b["id"]]
