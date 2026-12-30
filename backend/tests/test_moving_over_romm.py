"""Moving over from RomM, against made-up RomM answers (no real RomM)."""

from __future__ import annotations

import hashlib
import logging
import os

import httpx
import pytest
from sqlalchemy import select

from arcadarr.db import SessionLocal
from arcadarr.models import Collection, Edition, Game, collection_game
from arcadarr.services import moving_over as mo
from arcadarr.services.moving_over import romm

TOKEN = "rmm_made_up_token_0123456789"
QUEST = b"made up rom one"


def _roms():
    return [
        {
            "id": 1,
            "name": "Made-Up Quest",
            "fs_name": "Made-Up Quest (USA).sfc",
            "fs_path": "roms/snes",
            "platform_slug": "snes",
            "platform_fs_slug": "snes",
            "platform_name": "Super Nintendo",
            "sha1_hash": hashlib.sha1(QUEST).hexdigest(),
            "rom_user": {
                "last_played": "2024-12-24T15:30:00Z",
                "rating": 9,
                "hidden": False,
                "status": "finished",
            },
        },
        {
            "id": 2,
            "name": "Pretend Racer",
            "fs_name": "Pretend Racer (Europe).sfc",
            "fs_path": "roms/snes",
            "platform_slug": "snes",
            "platform_name": "Super Nintendo",
            "rom_user": {"hidden": True},
        },
        {
            "id": 3,
            "name": "Disc Thing",
            "fs_name": "Disc Thing.chd",
            "fs_path": "roms/psx",
            "platform_slug": "ps",
            "platform_fs_slug": "psx",
            "platform_name": "PlayStation",
        },
    ]


def _transport(seen: list, roms=None, status=200, collections=None):
    roms = _roms() if roms is None else roms

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        if status != 200:
            return httpx.Response(status, json={"detail": "no"})
        if request.url.path == "/api/roms":
            offset, limit = int(request.url.params["offset"]), int(request.url.params["limit"])
            return httpx.Response(200, json={"items": roms[offset : offset + limit], "total": len(roms)})
        if request.url.path == "/api/collections":
            return httpx.Response(
                200,
                json=collections
                if collections is not None
                else [
                    {"id": 1, "name": "Favourites", "is_favorite": True, "rom_ids": [1]},
                    {"id": 2, "name": "Couch Night", "is_favorite": False, "rom_ids": [1, 2, 77]},
                ],
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def _fresh(sample_platform):
    mo.reset_for_tests()
    yield
    mo.reset_for_tests()


def test_reads_roms_pages_collections_and_favourites(
    client, isolated_data_dir, monkeypatch
):  # client: every system seeded
    monkeypatch.setattr(romm, "PAGE", 2)  # two pages
    seen = []
    r = romm.read("http://romm.test:8080/", TOKEN, rom_dir="/roms", transport=_transport(seen))
    assert [q.url.params.get("offset") for q in seen if q.url.path == "/api/roms"] == ["0", "2"]
    by = {f.title: f for f in r.games}
    quest = by["Made-Up Quest"]
    assert quest.system == "snes" and quest.favourite and quest.collections == ["Couch Night"]
    assert quest.path == os.path.normpath("/roms/roms/snes/Made-Up Quest (USA).sfc")
    assert quest.last_played.year == 2024 and quest.play_count == 0  # RomM keeps no count
    assert quest.not_brought == {"rating": "9", "status": "finished"}
    assert by["Pretend Racer"].not_brought == {"hidden": "True"}
    assert by["Disc Thing"].system == "ps1"  # psx → PlayStation
    assert any("77" in x.value for x in r.leftovers)


def test_matches_by_romms_checksum_first(isolated_data_dir):
    sha1 = hashlib.sha1(QUEST).hexdigest()
    with SessionLocal() as s:
        from arcadarr.models import Platform

        pid = s.scalar(select(Platform.id).where(Platform.slug == "snes"))
        g = Game(title="A Different Name", slug="x", platform_id=pid)
        s.add(g)
        s.flush()
        s.add(Edition(game_id=g.id, file_path="/elsewhere/q.sfc", file_size=1, verification_hash=sha1))
        s.commit()
        gid = g.id
    read = romm.read("http://romm.test", TOKEN, rom_dir="/roms", transport=_transport([]))
    rows = mo.preview(read)
    quest = next(r for r in rows if r["title"] == "Made-Up Quest")
    assert (quest["status"], quest["game_id"], quest["how"]) == ("match", gid, "checksum")
    mo.apply(read, rows)
    with SessionLocal() as s:
        names = {
            c.name
            for c in s.scalars(
                select(Collection).join(collection_game).where(collection_game.c.game_id == gid)
            )
        }
        assert names == {"Favourites", "Couch Night"}


def test_a_refused_token_says_so_without_the_token(isolated_data_dir):
    with pytest.raises(romm.RommError) as e:
        romm.read("http://romm.test", TOKEN, rom_dir=None, transport=_transport([], status=401))
    assert "refused the token" in str(e.value) and TOKEN not in str(e.value)


@pytest.mark.parametrize("bad", ["romm.test", "ftp://romm.test", "file:///etc/passwd", ""])
def test_the_address_must_be_http(bad):
    with pytest.raises(romm.RommError):
        romm.check_address(bad)


def test_the_route_keeps_the_token_out_of_everything(client, isolated_data_dir, monkeypatch, caplog):
    real = httpx.Client

    def fake_client(*a, **kw):
        kw["transport"] = httpx.MockTransport(
            lambda req: (_ for _ in ()).throw(httpx.ConnectError(f"boom {TOKEN}"))
        )
        return real(*a, **kw)

    monkeypatch.setattr(romm.httpx, "Client", fake_client)
    caplog.set_level(logging.DEBUG)
    r = client.post("/api/moving-over/romm", json={"address": "http://romm.test", "token": TOKEN})
    assert r.status_code == 200
    mo.wait(10)
    job = client.get("/api/moving-over").json()["job"]
    assert job["phase"] == "failed" and "couldn't reach RomM" in job["message"]
    assert TOKEN not in str(job)
    assert TOKEN not in caplog.text
    assert TOKEN not in client.get("/api/moving-over/leftovers.csv").text


def test_the_route_previews(client, isolated_data_dir, monkeypatch):
    real = httpx.Client

    def fake_client(*a, **kw):
        kw["transport"] = _transport([])
        return real(*a, **kw)

    monkeypatch.setattr(romm.httpx, "Client", fake_client)
    r = client.post("/api/moving-over/romm", json={"address": "http://romm.test", "token": TOKEN})
    assert r.status_code == 200
    mo.wait(10)
    job = client.get("/api/moving-over").json()["job"]
    assert job["phase"] == "preview" and job["summary"]["new"] == 3
    assert TOKEN not in str(job)


def test_odd_values_in_romms_answer_are_skipped(isolated_data_dir):
    roms = [
        {"id": [1], "name": "List Id", "fs_name": "a.sfc"},
        {"id": 2, "name": ["not", "a", "word"], "fs_name": {"x": 1}},
        {"id": 3, "name": "Fine", "fs_name": "Fine.sfc", "platform_slug": ["snes"], "rom_user": "odd"},
        "not a rom",
    ]
    collections = [{"name": ["x"], "rom_ids": "1"}, {"name": "Real", "rom_ids": [3, "3", None, [3]]}, 5]
    r = romm.read(
        "http://romm:8080", TOKEN, rom_dir=None, transport=_transport([], roms, collections=collections)
    )
    assert [g.title for g in r.games] == ["Fine"]
    assert r.games[0].collections == ["Real"]


def test_a_very_deep_or_too_big_answer_is_refused(isolated_data_dir, monkeypatch):
    deep = httpx.MockTransport(lambda req: httpx.Response(200, content=b"[" * 100_000 + b"]" * 100_000))
    with pytest.raises(romm.RommError, match="readable"):
        romm.read("http://romm:8080", TOKEN, rom_dir=None, transport=deep)
    monkeypatch.setattr(romm, "MAX_ANSWER_BYTES", 1000)
    big = httpx.MockTransport(lambda req: httpx.Response(200, json={"items": [], "pad": "x" * 5000}))
    with pytest.raises(romm.RommError, match="too big"):
        romm.read("http://romm:8080", TOKEN, rom_dir=None, transport=big)


def test_the_whole_read_has_a_time_limit(isolated_data_dir, monkeypatch):
    monkeypatch.setattr(romm, "MAX_READ_SECONDS", -1)
    with pytest.raises(romm.RommError, match="too long"):
        romm.read("http://romm:8080", TOKEN, rom_dir=None, transport=_transport([]))
