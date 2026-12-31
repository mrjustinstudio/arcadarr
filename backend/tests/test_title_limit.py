"""A game's title is at most models.MAX_TITLE characters, checked where it
comes in. The column is Text, but the title is in two indexes and Postgres
refuses an index entry past about 2,700 bytes, so a longer one would be an
error on Postgres only. Each way in answers a 422 or skips the row instead."""

from __future__ import annotations

from arcadarr.models import MAX_TITLE, title_fits

LONG = "T" * (MAX_TITLE + 1)


def test_the_limit_fits_an_index_entry_in_any_text():
    # 4 bytes is the most a character takes in UTF-8.
    assert MAX_TITLE * 4 < 2700
    assert title_fits("x" * MAX_TITLE) and not title_fits(LONG)


def test_adding_a_game_refuses_a_title_too_long(client):
    r = client.post("/api/games", json={"title": LONG, "platform_slug": "n64"})
    assert r.status_code == 422
    ok = client.post("/api/games", json={"title": "x" * MAX_TITLE, "platform_slug": "n64"})
    assert ok.status_code == 201


def test_a_providers_title_too_long_is_a_422(client, monkeypatch):
    from types import SimpleNamespace

    from arcadarr import metadata

    found = SimpleNamespace(
        title=LONG, platform_slug="n64", cover_url=None, description=None, developer=None, publisher=None
    )
    monkeypatch.setattr(metadata, "get_provider", lambda name: SimpleNamespace(fetch=lambda pid: found))
    r = client.post("/api/games", json={"provider": "igdb", "provider_id": "1"})
    assert r.status_code == 422
    assert str(MAX_TITLE) in r.json()["detail"]


def test_a_list_import_skips_a_title_too_long(client):
    r = client.post(
        "/api/lists/import",
        json={"games": [{"platform_slug": "n64", "title": LONG}, {"platform_slug": "n64", "title": "Fine"}]},
    )
    body = r.json()
    assert r.status_code == 200, r.text
    assert body["created"] == 1 and body["skipped"] == 1
    assert "longer than" in body["skipped_reasons"][0]


def test_adding_a_discovery_with_a_title_too_long_is_a_422(client):
    from arcadarr.db import SessionLocal
    from arcadarr.models import DiscoveredCandidate

    with SessionLocal() as s:
        row = DiscoveredCandidate(provider="igdb", provider_id="1", title=LONG, platform_slug="n64")
        s.add(row)
        s.commit()
        rid = row.id
    assert client.post(f"/api/discover/{rid}/add").status_code == 422


def test_wanting_a_dat_title_too_long_skips_it(client, monkeypatch):
    from arcadarr.db import SessionLocal
    from arcadarr.models import Game, Platform
    from arcadarr.services import dat_catalog

    long_one = dat_catalog.CatalogGame(title=LONG, key=dat_catalog.normalize(LONG))
    fine = dat_catalog.CatalogGame(title="Fine", key=dat_catalog.normalize("Fine"))
    monkeypatch.setattr(dat_catalog, "catalog", lambda platform: [long_one, fine])
    with SessionLocal() as s:
        n64 = s.query(Platform).filter_by(slug="n64").one()
        added = dat_catalog.want(s, n64, [LONG, "Fine"])
        assert [g.title for g in added] == ["Fine"]
        assert s.query(Game).filter(Game.title == LONG).count() == 0


def test_the_cli_refuses_a_title_too_long(client, capsys):
    from arcadarr import cli

    rc = cli.dispatch(["add", LONG, "--platform", "n64", "--manual"])
    assert rc == 2
    assert str(MAX_TITLE) in capsys.readouterr().err


def test_a_long_publisher_imported_again_is_unchanged(client):
    entry = {"platform_slug": "n64", "title": "Same", "publisher": "P" * 400}
    first = client.post("/api/lists/import", json={"games": [entry]}).json()
    assert first["created"] == 1
    again = client.post("/api/lists/import", json={"games": [entry], "update_existing": True}).json()
    assert again["unchanged"] == 1 and again["updated"] == 0, again
