"""Platforms list (with counts) + Wanted derived list."""

from __future__ import annotations


def test_list_platforms_includes_seeded(client):
    res = client.get("/api/platforms")
    assert res.status_code == 200
    slugs = {p["slug"] for p in res.json()}
    assert {"nes", "snes", "n64", "gb", "gba", "ps1"}.issubset(slugs)


def test_list_platforms_counts(client):
    client.post("/api/games", json={"title": "A", "platform_slug": "nes"})
    client.post("/api/games", json={"title": "B", "platform_slug": "nes"})
    client.post("/api/games", json={"title": "C", "platform_slug": "snes"})
    rows = {p["slug"]: p["game_count"] for p in client.get("/api/platforms").json()}
    assert rows["nes"] == 2
    assert rows["snes"] == 1
    assert rows["n64"] == 0


def test_get_platform_by_slug(client):
    res = client.get("/api/platforms/snes")
    assert res.status_code == 200
    assert res.json()["short_name"] == "SNES"


def test_get_platform_404(client):
    assert client.get("/api/platforms/zxspectrum").status_code == 404


def test_wanted_excludes_games_with_editions(client, session):
    g1 = client.post("/api/games", json={"title": "A", "platform_slug": "nes"}).json()
    g2 = client.post("/api/games", json={"title": "B", "platform_slug": "nes"}).json()

    # Add an edition for game B.
    from arcadarr.models import Edition

    s = next(_ for _ in [session])
    s.add(Edition(game_id=g2["id"], file_path="/x.nes", region="USA"))
    s.commit()

    titles = {g["title"] for g in client.get("/api/wanted").json()}
    assert "A" in titles
    assert "B" not in titles


def test_wanted_excludes_unmonitored(client):
    client.post(
        "/api/games", json={"title": "Watching", "platform_slug": "nes", "monitored": True}
    )
    client.post(
        "/api/games", json={"title": "Ignored", "platform_slug": "nes", "monitored": False}
    )
    titles = {g["title"] for g in client.get("/api/wanted").json()}
    assert titles == {"Watching"}
