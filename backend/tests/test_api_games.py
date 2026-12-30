"""Games CRUD endpoint tests."""

from __future__ import annotations


def test_list_games_empty(client):
    res = client.get("/api/games")
    assert res.status_code == 200
    assert res.json() == []


def test_create_game_manual(client):
    res = client.post(
        "/api/games",
        json={"title": "Tetris", "platform_slug": "gb", "monitored": True},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["title"] == "Tetris"
    assert body["slug"] == "tetris"
    assert body["monitored"] is True
    assert body["status"] == "wanted"
    assert body["platform"]["slug"] == "gb"


def test_create_game_rejects_unknown_platform(client):
    res = client.post("/api/games", json={"title": "X", "platform_slug": "doesnotexist"})
    assert res.status_code == 400


def test_create_game_requires_title_or_provider(client):
    res = client.post("/api/games", json={"platform_slug": "gb"})
    assert res.status_code == 400


def test_create_game_rejects_duplicate(client):
    body = {"title": "Metroid", "platform_slug": "nes"}
    assert client.post("/api/games", json=body).status_code == 201
    res = client.post("/api/games", json=body)
    assert res.status_code == 409


def test_list_games_filters_by_platform(client):
    client.post("/api/games", json={"title": "Mario Kart 64", "platform_slug": "n64"})
    client.post("/api/games", json={"title": "Tetris", "platform_slug": "gb"})

    n64 = client.get("/api/games?platform=n64").json()
    assert len(n64) == 1
    assert n64[0]["title"] == "Mario Kart 64"


def test_list_games_filters_by_monitored(client):
    client.post("/api/games", json={"title": "A", "platform_slug": "nes", "monitored": True})
    client.post("/api/games", json={"title": "B", "platform_slug": "nes", "monitored": False})
    monitored = client.get("/api/games?monitored=true").json()
    unmonitored = client.get("/api/games?monitored=false").json()
    assert {g["title"] for g in monitored} == {"A"}
    assert {g["title"] for g in unmonitored} == {"B"}


def test_list_games_searches_title(client):
    client.post("/api/games", json={"title": "Super Mario 64", "platform_slug": "n64"})
    client.post("/api/games", json={"title": "Goldeneye 007", "platform_slug": "n64"})
    res = client.get("/api/games?q=mario").json()
    assert len(res) == 1
    assert "Mario" in res[0]["title"]


def test_get_game_detail(client):
    created = client.post("/api/games", json={"title": "Castlevania", "platform_slug": "nes"}).json()
    res = client.get(f"/api/games/{created['id']}")
    assert res.status_code == 200
    body = res.json()
    assert body["title"] == "Castlevania"
    assert body["editions"] == []
    assert body["grabs"] == []
    assert body["platform"]["slug"] == "nes"


def test_get_game_404(client):
    assert client.get("/api/games/9999").status_code == 404


def test_patch_game_monitored(client):
    g = client.post("/api/games", json={"title": "Zelda", "platform_slug": "nes"}).json()
    res = client.patch(f"/api/games/{g['id']}", json={"monitored": False})
    assert res.status_code == 200
    assert res.json()["monitored"] is False


def test_patch_respects_field_locks(client):
    g = client.post("/api/games", json={"title": "Original Title", "platform_slug": "nes"}).json()
    client.patch(f"/api/games/{g['id']}", json={"field_locks": ["title"]})
    res = client.patch(f"/api/games/{g['id']}", json={"title": "Locked Title"})
    assert res.status_code == 200
    # title was locked, so it stayed.
    assert res.json()["title"] == "Original Title"


def test_delete_game(client):
    g = client.post("/api/games", json={"title": "Doomed", "platform_slug": "nes"}).json()
    assert client.delete(f"/api/games/{g['id']}").status_code == 204
    assert client.get(f"/api/games/{g['id']}").status_code == 404


def test_list_games_sorts_on_the_server(client):
    from datetime import date

    from arcadarr.db import SessionLocal
    from arcadarr.models import Game

    dates = {"banjo": date(1998, 6, 29), "Advance Wars": date(2001, 9, 10)}
    for title, slug in [("banjo", "n64"), ("Advance Wars", "gba"), ("Chrono Trigger", "snes")]:
        gid = client.post("/api/games", json={"title": title, "platform_slug": slug}).json()["id"]
        if title in dates:
            with SessionLocal() as s:
                s.get(Game, gid).release_date = dates[title]
                s.commit()

    def titles(sort):
        return [g["title"] for g in client.get(f"/api/games?sort={sort}").json()]

    assert titles("title") == ["Advance Wars", "banjo", "Chrono Trigger"]  # case-insensitive
    assert titles("added") == ["Chrono Trigger", "Advance Wars", "banjo"]
    assert titles("released") == ["Advance Wars", "banjo", "Chrono Trigger"]  # no date last
    assert titles("system")[0] == "Advance Wars"  # Game Boy Advance before Nintendo 64
    assert client.get("/api/games?sort=nonsense").status_code == 422
    # Paging follows the order: page 2 starts where page 1 ended.
    page2 = client.get("/api/games?sort=added&limit=1&offset=1").json()
    assert [g["title"] for g in page2] == ["Advance Wars"]
