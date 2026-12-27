"""Bulk + pagination + per-game refresh + per-game indexer search."""

from __future__ import annotations

import pytest


# ---------- pagination ----------


def test_total_count_header_present(client):
    res = client.get("/api/games")
    assert "X-Total-Count" in res.headers
    assert res.headers["X-Total-Count"] == "0"


def test_total_count_reflects_full_set(client):
    for i in range(5):
        client.post("/api/games", json={"title": f"Game {i}", "platform_slug": "n64"})
    res = client.get("/api/games?limit=2")
    assert res.headers["X-Total-Count"] == "5"
    assert len(res.json()) == 2


def test_pagination_offsets(client):
    for i in range(5):
        client.post("/api/games", json={"title": f"Game {i:02d}", "platform_slug": "n64"})
    page1 = client.get("/api/games?limit=2&offset=0").json()
    page2 = client.get("/api/games?limit=2&offset=2").json()
    page3 = client.get("/api/games?limit=2&offset=4").json()
    assert [g["title"] for g in page1] == ["Game 00", "Game 01"]
    assert [g["title"] for g in page2] == ["Game 02", "Game 03"]
    assert [g["title"] for g in page3] == ["Game 04"]


# ---------- bulk ops ----------


@pytest.fixture
def trio(client):
    a = client.post("/api/games", json={"title": "A", "platform_slug": "n64"}).json()
    b = client.post("/api/games", json={"title": "B", "platform_slug": "n64"}).json()
    c = client.post("/api/games", json={"title": "C", "platform_slug": "n64"}).json()
    return [a["id"], b["id"], c["id"]]


def test_bulk_unmonitor(client, trio):
    res = client.post("/api/games/bulk", json={"ids": trio, "action": "unmonitor"}).json()
    assert res["affected"] == 3
    games = client.get("/api/games").json()
    assert all(g["monitored"] is False for g in games)


def test_bulk_monitor_after_unmonitor(client, trio):
    client.post("/api/games/bulk", json={"ids": trio, "action": "unmonitor"})
    client.post("/api/games/bulk", json={"ids": trio[:2], "action": "monitor"})
    monitored_ids = {g["id"] for g in client.get("/api/games").json() if g["monitored"]}
    assert monitored_ids == set(trio[:2])


def test_bulk_delete(client, trio):
    res = client.post("/api/games/bulk", json={"ids": [trio[0]], "action": "delete"}).json()
    assert res["affected"] == 1
    remaining = {g["id"] for g in client.get("/api/games").json()}
    assert trio[0] not in remaining
    assert trio[1] in remaining


def test_bulk_empty_ids(client):
    res = client.post("/api/games/bulk", json={"ids": [], "action": "monitor"}).json()
    assert res["affected"] == 0


def test_bulk_unknown_ids_silently_ignored(client):
    res = client.post("/api/games/bulk", json={"ids": [999], "action": "monitor"}).json()
    assert res["affected"] == 0


def test_bulk_invalid_action_returns_422(client, trio):
    res = client.post("/api/games/bulk", json={"ids": trio, "action": "explode"})
    assert res.status_code == 422


# ---------- per-game refresh ----------


def test_refresh_returns_404_for_missing(client):
    assert client.post("/api/games/9999/refresh").status_code == 404


def test_refresh_stamps_last_refreshed_at(client):
    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    res = client.post(f"/api/games/{g['id']}/refresh")
    assert res.status_code == 200
    body = res.json()
    assert body["last_refreshed_at"] is not None


def test_refresh_applies_provider_fields(client, monkeypatch):
    g = client.post(
        "/api/games", json={"title": "Mario", "platform_slug": "n64"}
    ).json()
    # Pin an igdb_id so refresh has somewhere to look.
    from arcadarr.db import SessionLocal
    from arcadarr.models import Game

    with SessionLocal() as s:
        s.get(Game, g["id"]).igdb_id = 42
        s.commit()

    from arcadarr import metadata
    from arcadarr.metadata.base import GameCandidate

    class Fake:
        name = "igdb"

        def fetch(self, _id):
            return GameCandidate(
                provider="igdb", provider_id="42", title="Mario",
                publisher="Nintendo", description="Plumber stuff.",
            )

    monkeypatch.setattr(
        metadata, "get_provider", lambda name: Fake() if name == "igdb" else None
    )
    res = client.post(f"/api/games/{g['id']}/refresh").json()
    assert res["publisher"] == "Nintendo"
    assert res["description"] == "Plumber stuff."


# ---------- per-game indexer search ----------


def test_search_indexers_404_for_missing(client):
    assert client.get("/api/games/9999/search-indexers").status_code == 404


def test_search_indexers_no_indexer_configured(client):
    g = client.post("/api/games", json={"title": "X", "platform_slug": "n64"}).json()
    res = client.get(f"/api/games/{g['id']}/search-indexers").json()
    assert res["query"] == "X"
    assert res["results"] == []


def test_search_indexers_returns_normalised_results(client, monkeypatch):
    from arcadarr import runtime_config
    from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer

    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")

    monkeypatch.setattr(
        ProwlarrIndexer,
        "_get",
        lambda self, p, params=None: [
            {"title": "Mario (USA)", "downloadUrl": "magnet:abc",
             "size": 8 * 1024 * 1024, "seeders": 12, "indexer": "test"}
        ],
    )

    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    res = client.get(f"/api/games/{g['id']}/search-indexers").json()
    assert len(res["results"]) == 1
    assert res["results"][0]["title"] == "Mario (USA)"
    assert res["results"][0]["seeders"] == 12
