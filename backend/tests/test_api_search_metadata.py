"""/api/search and /api/metadata endpoints."""

from __future__ import annotations

import pytest

from arcadarr import metadata as md
from arcadarr.metadata.base import GameCandidate
from arcadarr.metadata.igdb import IGDBProvider


def test_search_returns_library_hits(client):
    client.post("/api/games", json={"title": "Final Fantasy VII", "platform_slug": "ps1"})
    res = client.get("/api/search?q=final&include_metadata=false")
    assert res.status_code == 200
    body = res.json()
    assert len(body["library"]) == 1
    assert body["library"][0]["title"] == "Final Fantasy VII"
    assert body["candidates"] == []


def test_search_excludes_metadata_when_unset(client):
    res = client.get("/api/search?q=mario").json()
    # No providers configured → no candidates.
    assert res["candidates"] == []


def test_metadata_providers_lists_known(client):
    res = client.get("/api/metadata/providers").json()
    names = {p["name"] for p in res}
    assert names == {"igdb", "thegamesdb", "mobygames", "screenscraper"}
    # Default state: nothing configured.
    assert all(p["configured"] is False for p in res)


def test_metadata_providers_marks_igdb_configured_after_setup(client):
    client.put(
        "/api/settings",
        json={
            "values": {
                "metadata.igdb.client_id": "abc",
                "metadata.igdb.client_secret": "xyz",
            }
        },
    )
    rows = client.get("/api/metadata/providers").json()
    by_name = {p["name"]: p for p in rows}
    assert by_name["igdb"]["configured"] is True


def test_metadata_search_via_specific_provider(client, monkeypatch):
    client.put(
        "/api/settings",
        json={
            "values": {
                "metadata.igdb.client_id": "abc",
                "metadata.igdb.client_secret": "xyz",
            }
        },
    )

    def fake_post(self, endpoint, body):
        return [{"id": 1, "name": "Returned Game", "platforms": [4]}]

    monkeypatch.setattr(IGDBProvider, "_post", fake_post)
    res = client.get("/api/metadata/search?q=anything&provider=igdb")
    assert res.status_code == 200
    body = res.json()
    assert body[0]["title"] == "Returned Game"
    assert body[0]["platform_slug"] == "n64"


def test_metadata_search_unknown_provider_400(client):
    assert client.get("/api/metadata/search?q=x&provider=zzz").status_code == 400


def test_metadata_test_connection_unconfigured(client):
    res = client.post("/api/metadata/test/igdb").json()
    assert res["ok"] is False
    assert "not configured" in res["message"]


def test_search_includes_candidates_when_configured(client, monkeypatch):
    """End-to-end: with the chain monkeypatched to return candidates,
    /api/search should include them."""
    monkeypatch.setattr(
        md,
        "search_metadata",
        lambda q, platform_slug=None: [
            GameCandidate(
                provider="fake",
                provider_id="1",
                title="Mocked Mario",
                platform_slug="n64",
                score=0.95,
            )
        ],
    )
    res = client.get("/api/search?q=mario").json()
    assert res["candidates"][0]["title"] == "Mocked Mario"
