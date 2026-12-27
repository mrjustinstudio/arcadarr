"""B18: Collections, Franchises, MonitorRules, presets, retry, indexer health."""

from __future__ import annotations

import pytest


# ---------- collections ----------


def test_create_collection(client):
    res = client.post("/api/collections", json={"name": "JRPGs"}).json()
    assert res["name"] == "JRPGs"
    assert res["slug"] == "jrpgs"
    assert res["game_count"] == 0


def test_collection_dup_409(client):
    client.post("/api/collections", json={"name": "Same"})
    assert client.post("/api/collections", json={"name": "Same"}).status_code == 409


def test_add_remove_games_to_collection(client):
    c = client.post("/api/collections", json={"name": "Mine"}).json()
    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    res = client.post(f"/api/collections/{c['id']}/games", json={"game_ids": [g["id"]]}).json()
    assert res["added"] == [g["id"]]
    detail = client.get(f"/api/collections/{c['id']}/games").json()
    assert any(x["id"] == g["id"] for x in detail["games"])
    client.delete(f"/api/collections/{c['id']}/games/{g['id']}")
    after = client.get(f"/api/collections/{c['id']}/games").json()
    assert all(x["id"] != g["id"] for x in after["games"])


def test_collection_monitor_propagates(client):
    c = client.post("/api/collections", json={"name": "Watch"}).json()
    g1 = client.post("/api/games", json={"title": "A", "platform_slug": "nes"}).json()
    g2 = client.post("/api/games", json={"title": "B", "platform_slug": "nes"}).json()
    client.post(f"/api/collections/{c['id']}/games", json={"game_ids": [g1["id"], g2["id"]]})
    res = client.post(f"/api/collections/{c['id']}/monitor", json={"monitored": False}).json()
    assert res["affected"] == 2
    games = client.get("/api/games").json()
    assert all(g["monitored"] is False for g in games)


def test_patch_collection_renames_slug(client):
    c = client.post("/api/collections", json={"name": "Old"}).json()
    res = client.patch(f"/api/collections/{c['id']}", json={"name": "New name"}).json()
    assert res["slug"] == "new-name"


def test_delete_collection(client):
    c = client.post("/api/collections", json={"name": "Bye"}).json()
    assert client.delete(f"/api/collections/{c['id']}").status_code == 204
    assert all(x["id"] != c["id"] for x in client.get("/api/collections").json())


# ---------- franchises ----------


def test_create_franchise(client):
    res = client.post("/api/franchises", json={"name": "Castlevania", "igdb_id": 24}).json()
    assert res["slug"] == "castlevania"
    assert res["igdb_id"] == 24
    assert res["game_count"] == 0


def test_franchise_dup_409(client):
    client.post("/api/franchises", json={"name": "Mario"})
    assert client.post("/api/franchises", json={"name": "Mario"}).status_code == 409


def test_franchise_member_count_via_game_field(client):
    f = client.post("/api/franchises", json={"name": "Series"}).json()
    g = client.post("/api/games", json={"title": "X", "platform_slug": "n64"}).json()

    from arcadarr.db import SessionLocal
    from arcadarr.models import Game

    with SessionLocal() as s:
        s.get(Game, g["id"]).franchise_id = f["id"]
        s.commit()

    rows = client.get("/api/franchises").json()
    target = next(r for r in rows if r["id"] == f["id"])
    assert target["game_count"] == 1


def test_delete_franchise_clears_membership(client):
    f = client.post("/api/franchises", json={"name": "Drop"}).json()
    g = client.post("/api/games", json={"title": "X", "platform_slug": "n64"}).json()

    from arcadarr.db import SessionLocal
    from arcadarr.models import Game

    with SessionLocal() as s:
        s.get(Game, g["id"]).franchise_id = f["id"]
        s.commit()

    client.delete(f"/api/franchises/{f['id']}")
    detail = client.get(f"/api/games/{g['id']}").json()
    # franchise_id is on Game so it's null after delete; surface via raw row.
    with SessionLocal() as s:
        row = s.get(Game, g["id"])
        assert row.franchise_id is None
    assert detail  # used


# ---------- monitor rules ----------


def test_create_monitor_rule(client):
    res = client.post(
        "/api/monitor-rules",
        json={"name": "Treasure", "kind": "developer", "value": "Treasure"},
    ).json()
    assert res["kind"] == "developer"


def test_monitor_rule_invalid_kind(client):
    res = client.post(
        "/api/monitor-rules",
        json={"name": "X", "kind": "bogus", "value": "x"},
    )
    assert res.status_code == 400


def test_monitor_rule_dup_409(client):
    client.post("/api/monitor-rules",
                json={"name": "K", "kind": "developer", "value": "x"})
    assert client.post("/api/monitor-rules",
                       json={"name": "K", "kind": "developer", "value": "x"}).status_code == 409


def test_monitor_rule_match_helper(client):
    from arcadarr.api.monitor_rules import candidate_matches_rule
    from arcadarr.metadata.base import GameCandidate

    class _R:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    rule = _R(name="r", kind="developer", value="Treasure",
              platform_slug=None, enabled=True)
    cand = GameCandidate(
        provider="igdb", provider_id="1", title="X",
        platform_slug="n64", developer="Treasure Co Ltd",
    )
    assert candidate_matches_rule(cand, rule) is True

    nope = GameCandidate(
        provider="igdb", provider_id="2", title="Y",
        platform_slug="n64", developer="Konami",
    )
    assert candidate_matches_rule(nope, rule) is False


# ---------- presets ----------


def test_list_presets(client):
    rows = client.get("/api/quality-presets").json()
    ids = {p["id"] for p in rows}
    assert {"usa-verified", "japan-verified", "any-clean"}.issubset(ids)


def test_apply_preset_creates_profile(client):
    res = client.post("/api/quality-presets/apply", json={"preset_id": "usa-verified"}).json()
    assert res["name"] == "USA verified-only"
    assert res["require_verified"] is True
    profiles = client.get("/api/quality").json()
    assert any(p["name"] == "USA verified-only" for p in profiles)


def test_apply_preset_idempotent(client):
    a = client.post("/api/quality-presets/apply", json={"preset_id": "any-clean"}).json()
    b = client.post("/api/quality-presets/apply", json={"preset_id": "any-clean"}).json()
    assert a["id"] == b["id"]  # update, not duplicate


def test_apply_unknown_preset_404(client):
    assert client.post("/api/quality-presets/apply",
                       json={"preset_id": "no-such"}).status_code == 404


# ---------- indexer health ----------


def test_indexer_health_initially_empty(client):
    assert client.get("/api/indexers/health").json()["indexers"] == []


def test_indexer_health_records_success(client, monkeypatch):
    from arcadarr import runtime_config
    from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer

    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")

    monkeypatch.setattr(
        ProwlarrIndexer, "_get",
        lambda self, p, params=None: [{"title": "X", "size": 1, "seeders": 5,
                                        "downloadUrl": "magnet:abc"}],
    )

    client.get("/api/indexers/search?q=anything")
    rows = client.get("/api/indexers/health").json()["indexers"]
    pw = next(r for r in rows if r["name"] == "Prowlarr")
    assert pw["success_count"] == 1
    assert pw["fail_count"] == 0


def test_indexer_health_records_failure(client, monkeypatch):
    from arcadarr import runtime_config
    from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer

    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")

    def boom(self, p, params=None):
        raise RuntimeError("upstream down")

    monkeypatch.setattr(ProwlarrIndexer, "_get", boom)
    client.get("/api/indexers/search?q=anything")
    rows = client.get("/api/indexers/health").json()["indexers"]
    pw = next(r for r in rows if r["name"] == "Prowlarr")
    assert pw["fail_count"] == 1
    assert "upstream down" in pw["last_status"]


# ---------- retry policy ----------


def test_grab_failure_records_retry_after(client, monkeypatch):
    from arcadarr import runtime_config
    from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer
    from arcadarr.services import grab_sweep

    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    runtime_config.set_value("grab.retry.base_delay_seconds", 60)

    monkeypatch.setattr(
        ProwlarrIndexer, "_get",
        lambda self, p, params=None: [{
            "title": "Mario (USA)",
            "downloadUrl": "magnet:?xt=urn:btih:" + "f" * 40,
            "size": 1, "seeders": 5,
        }],
    )

    from arcadarr.download.qbittorrent import QBittorrentClient
    monkeypatch.setattr(
        QBittorrentClient, "add",
        lambda self, url, **kw: (_ for _ in ()).throw(RuntimeError("network down")),
    )

    client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"})
    grab_sweep.run_grab_sweep(pacing_seconds=0)

    history = client.get("/api/history").json()
    assert len(history) == 1
    assert history[0]["status"] == "failed"
    # retry_after_at not surfaced through history yet, but row exists in DB.
    from arcadarr.db import SessionLocal
    from arcadarr.models import Grab

    with SessionLocal() as s:
        rows = s.query(Grab).all()
        assert rows[0].retry_after_at is not None
        assert rows[0].retry_count == 1
