"""DiscoveredCandidate model + /api/discover endpoint behavior."""

from __future__ import annotations

import pytest

from arcadarr import metadata, runtime_config
from arcadarr.metadata.base import GameCandidate
from arcadarr.services import discovery


@pytest.fixture
def seeded_discovery(client, monkeypatch):
    """Run a discovery sweep so the DiscoveredCandidate table has rows."""
    client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"})
    candidates = [
        GameCandidate(provider="igdb", provider_id="11", title="Banjo-Kazooie", platform_slug="n64"),
        GameCandidate(provider="igdb", provider_id="12", title="Goldeneye 007", platform_slug="n64"),
    ]

    class _Fake:
        name = "igdb"

        def search(self, q, slug):
            return list(candidates)

    monkeypatch.setattr(metadata, "configured_providers", lambda: [_Fake()])
    discovery.run_discovery(query="x")


def test_discoveries_persisted(client, seeded_discovery):
    rows = client.get("/api/discover").json()
    titles = {r["title"] for r in rows}
    assert {"Banjo-Kazooie", "Goldeneye 007"}.issubset(titles)


def test_discovery_dedupe_via_unique_constraint(client, monkeypatch):
    """Running the loop twice with the same candidate doesn't create
    duplicate rows — last_seen_at refreshes on the existing row."""
    client.post("/api/games", json={"title": "X", "platform_slug": "n64"})

    candidate = GameCandidate(
        provider="igdb", provider_id="42", title="Repeat", platform_slug="n64"
    )

    class _Fake:
        name = "igdb"

        def search(self, q, slug):
            return [candidate]

    monkeypatch.setattr(metadata, "configured_providers", lambda: [_Fake()])
    discovery.run_discovery(query="x")
    discovery.run_discovery(query="x")
    rows = client.get("/api/discover").json()
    repeats = [r for r in rows if r["title"] == "Repeat"]
    assert len(repeats) == 1


def test_dismiss_hides_by_default(client, seeded_discovery):
    rows = client.get("/api/discover").json()
    target = next(r for r in rows if r["title"] == "Banjo-Kazooie")
    res = client.post(f"/api/discover/{target['id']}/dismiss").json()
    assert res["dismissed"] is True

    after = client.get("/api/discover").json()
    assert all(r["title"] != "Banjo-Kazooie" for r in after)

    after_with = client.get("/api/discover?include_dismissed=true").json()
    assert any(r["title"] == "Banjo-Kazooie" for r in after_with)


def test_restore_clears_dismissed(client, seeded_discovery):
    rows = client.get("/api/discover").json()
    target = next(r for r in rows if r["title"] == "Banjo-Kazooie")
    client.post(f"/api/discover/{target['id']}/dismiss")
    res = client.post(f"/api/discover/{target['id']}/restore").json()
    assert res["dismissed"] is False


def test_add_creates_game(client, seeded_discovery, monkeypatch):
    """Promote a discovery to a Game. The endpoint tries to fetch
    fresh metadata; we mock the provider to return None so it falls
    back to the stored discovery fields."""
    monkeypatch.setattr(metadata, "get_provider", lambda name: None)

    rows = client.get("/api/discover").json()
    target = next(r for r in rows if r["title"] == "Goldeneye 007")
    res = client.post(f"/api/discover/{target['id']}/add").json()
    assert res["added_game_id"] is not None

    # The game now exists in the library.
    games = client.get("/api/games").json()
    titles = {g["title"] for g in games}
    assert "Goldeneye 007" in titles


def test_add_idempotent(client, seeded_discovery, monkeypatch):
    monkeypatch.setattr(metadata, "get_provider", lambda name: None)
    rows = client.get("/api/discover").json()
    target = next(r for r in rows if r["title"] == "Banjo-Kazooie")
    first = client.post(f"/api/discover/{target['id']}/add").json()
    again = client.post(f"/api/discover/{target['id']}/add").json()
    assert first["added_game_id"] == again["added_game_id"]


def test_add_404_for_missing(client):
    assert client.post("/api/discover/9999/add").status_code == 404


def test_add_400_when_no_platform_slug(client):
    """Discovery rows without a platform can't be auto-added."""
    from arcadarr.db import SessionLocal
    from arcadarr.models import DiscoveredCandidate

    with SessionLocal() as s:
        row = DiscoveredCandidate(
            provider="igdb", provider_id="999", title="Mystery", platform_slug=None
        )
        s.add(row)
        s.commit()
        rid = row.id

    res = client.post(f"/api/discover/{rid}/add")
    assert res.status_code == 400


def test_list_excludes_added_by_default(client, seeded_discovery, monkeypatch):
    monkeypatch.setattr(metadata, "get_provider", lambda name: None)
    rows = client.get("/api/discover").json()
    target = next(r for r in rows if r["title"] == "Banjo-Kazooie")
    client.post(f"/api/discover/{target['id']}/add")

    after = client.get("/api/discover").json()
    titles = {r["title"] for r in after}
    assert "Banjo-Kazooie" not in titles
    assert "Goldeneye 007" in titles
