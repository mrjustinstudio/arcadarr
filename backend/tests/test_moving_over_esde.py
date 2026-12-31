"""Moving over from ES-DE, with made-up gamelists, collections and ROMs."""

from __future__ import annotations

import io
import os
import stat
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import select

from arcadarr.db import SessionLocal
from arcadarr.models import Collection, CouchPlay, CouchProfile, Edition, Game, Platform, collection_game
from arcadarr.services import moving_over as mo
from arcadarr.services.moving_over import esde
from arcadarr.services.moving_over.safe_files import UnsafeFile, read_entries, unpack

SNES_LIST = """<?xml version="1.0"?>
<gameList>
  <game>
    <path>./Made-Up Quest (USA).sfc</path>
    <name>Made-Up Quest</name>
    <favorite>true</favorite>
    <playcount>7</playcount>
    <lastplayed>20241224T153000</lastplayed>
    <rating>0.8</rating>
  </game>
  <game>
    <path>./Pretend Racer (Europe).sfc</path>
    <name>Pretend Racer</name>
    <hidden>true</hidden>
    <lastplayed>not-a-date-time</lastplayed>
  </game>
  <game>
    <path>./Not Here (USA).sfc</path>
    <name>Not Here</name>
  </game>
</gameList>
"""

ODD_LIST = """<?xml version="1.0"?>
<gameList><game><path>./x.bin</path><name>Strange Thing</name></game></gameList>
"""


def _esde(tmp_path: Path) -> Path:
    root = tmp_path / "ES-DE"
    (root / "gamelists" / "snes").mkdir(parents=True)
    (root / "gamelists" / "snes" / "gamelist.xml").write_text(SNES_LIST, encoding="utf-8")
    (root / "gamelists" / "madeupbox").mkdir()
    (root / "gamelists" / "madeupbox" / "gamelist.xml").write_text(ODD_LIST, encoding="utf-8")
    (root / "collections").mkdir()
    (root / "collections" / "custom-Couch Night.cfg").write_text(
        "%ROMPATH%/snes/Made-Up Quest (USA).sfc\n%ROMPATH%/snes/Pretend Racer (Europe).sfc\n"
        "%ROMPATH%/snes/Gone (USA).sfc\n",
        encoding="utf-8",
    )
    return root


def _roms(library: Path) -> Path:
    snes = library / "snes"
    snes.mkdir(parents=True, exist_ok=True)
    (snes / "Made-Up Quest (USA).sfc").write_bytes(b"made up rom one")
    (snes / "Pretend Racer (Europe).sfc").write_bytes(b"made up rom two")
    return library


@pytest.fixture(autouse=True)
def _fresh(sample_platform):  # SNES, as the app seeds it
    mo.reset_for_tests()
    yield
    mo.reset_for_tests()


def _read(tmp_path, isolated_data_dir):
    library = _roms(isolated_data_dir / "library")
    return esde.read(_esde(tmp_path), rom_dir=str(library))


# ---- reading ------------------------------------------------------------------


def test_reads_games_favourites_plays_and_collections(tmp_path, isolated_data_dir):
    r = _read(tmp_path, isolated_data_dir)
    by = {f.title: f for f in r.games}
    quest = by["Made-Up Quest"]
    assert quest.system == "snes"
    assert quest.path == os.path.normpath(
        str(isolated_data_dir / "library" / "snes" / "Made-Up Quest (USA).sfc")
    )
    assert quest.favourite and quest.play_count == 7
    assert quest.last_played.year == 2024 and quest.last_played.hour == 15
    assert quest.collections == ["Couch Night"]
    assert quest.not_brought == {"rating": "0.8"}  # listed with its value, not brought
    assert by["Pretend Racer"].last_played is None
    assert by["Pretend Racer"].not_brought == {"hidden": "true"}
    assert by["Strange Thing"].system is None  # a system Arcadarr doesn't know
    gone = [x for x in r.leftovers if "Gone" in x.value]
    assert gone and gone[0].why == "not in a gamelist"


def test_a_folder_without_gamelists_says_so(tmp_path):
    with pytest.raises(UnsafeFile, match="No gamelist.xml"):
        esde.read(tmp_path, rom_dir=str(tmp_path))


def test_their_absolute_paths_are_swapped_for_arcadarrs(tmp_path):
    root = tmp_path / "ES-DE"
    (root / "gamelists" / "snes").mkdir(parents=True)
    (root / "gamelists" / "snes" / "gamelist.xml").write_text(
        "<gameList><game><path>/home/pi/ROMs/snes/A (USA).sfc</path><name>A</name></game></gameList>"
    )
    r = esde.read(root, rom_dir="/roms", their_rom_dir="/home/pi/ROMs")
    assert r.games[0].path == os.path.normpath("/roms/snes/A (USA).sfc")


# ---- preview and confirm ------------------------------------------------------------


def _platform_id(s, slug="snes"):
    return s.scalar(select(Platform.id).where(Platform.slug == slug))


def test_preview_saves_nothing_and_sorts_the_rows(tmp_path, isolated_data_dir):
    with SessionLocal() as s:
        pid = _platform_id(s)
        s.add_all(
            [
                Game(title="Not Here", slug="a", platform_id=pid),
                Game(title="Not Here", slug="b", platform_id=pid),
            ]
        )
        s.commit()
        before = s.query(Game).count()
    rows = mo.preview(_read(tmp_path, isolated_data_dir))
    status = {r["title"]: r["status"] for r in rows}
    assert status == {
        "Made-Up Quest": "new",
        "Pretend Racer": "new",
        "Not Here": "choose",
        "Strange Thing": "unknown",
    }
    with SessionLocal() as s:
        assert s.query(Game).count() == before


def test_confirm_brings_everything_and_repeating_changes_nothing(tmp_path, isolated_data_dir):
    read = _read(tmp_path, isolated_data_dir)
    rows = mo.preview(read)
    out = mo.apply(read, rows, player={"name": "Sam"})
    assert out["done"]["games_added"] == 3 and out["done"]["files_added"] == 2  # Not Here: no file
    with SessionLocal() as s:
        quest = s.scalar(select(Game).where(Game.title == "Made-Up Quest"))
        assert quest.monitored is False  # nothing starts by itself
        names = {
            c.name
            for c in s.scalars(
                select(Collection).join(collection_game).where(collection_game.c.game_id == quest.id)
            )
        }
        assert names == {"Couch Night", "Favourites"}
        sam = s.scalar(select(CouchProfile).where(CouchProfile.name == "Sam"))
        play = s.get(CouchPlay, (sam.id, quest.id))
        assert play.play_count == 7 and play.last_played_at.year == 2024
        editions = s.query(Edition).count()
    whats = {(x["title"], x["what"], x["value"]) for x in out["leftovers"]}
    assert ("Made-Up Quest", "rating", "0.8") in whats
    assert ("Pretend Racer", "hidden", "true") in whats
    assert any(x["what"] == "file" and "Not Here" in x["value"] for x in out["leftovers"])
    assert any(x["why"] == "system Arcadarr doesn't know" for x in out["leftovers"])

    again = mo.apply(read, mo.preview(read), player={"name": "Sam"})
    assert again["done"]["games_added"] == 0 and again["done"]["files_added"] == 0
    assert again["done"]["collections"] == 0
    with SessionLocal() as s:
        assert s.query(Edition).count() == editions
        assert s.get(CouchPlay, (sam.id, quest.id)).play_count == 7  # the higher, not added up


def test_a_choose_one_row_uses_the_pick(tmp_path, isolated_data_dir):
    with SessionLocal() as s:
        pid = _platform_id(s)
        a, b = (
            Game(title="Not Here", slug="a", platform_id=pid),
            Game(title="Not Here", slug="b", platform_id=pid),
        )
        s.add_all([a, b])
        s.commit()
        b_id = b.id
    read = _read(tmp_path, isolated_data_dir)
    rows = mo.preview(read)
    key = next(r["key"] for r in rows if r["status"] == "choose")
    mo.apply(read, rows, choices={key: b_id})
    with SessionLocal() as s:
        assert s.query(Game).where(Game.title == "Not Here").count() == 2  # none added


def test_a_file_already_known_is_matched_not_doubled(tmp_path, isolated_data_dir):
    library = _roms(isolated_data_dir / "library")
    path = os.path.normpath(str(library / "snes" / "Made-Up Quest (USA).sfc"))
    with SessionLocal() as s:
        g = Game(title="Made-Up Quest", slug="q", platform_id=_platform_id(s))
        s.add(g)
        s.flush()
        s.add(Edition(game_id=g.id, file_path=path, file_size=1))
        s.commit()
    rows = mo.preview(esde.read(_esde(tmp_path), rom_dir=str(library)))
    assert next(r for r in rows if r["title"] == "Made-Up Quest")["status"] == "already"


def test_files_outside_library_folders_arent_added(tmp_path, isolated_data_dir):
    elsewhere = _roms(tmp_path / "elsewhere")
    read = esde.read(_esde(tmp_path), rom_dir=str(elsewhere))
    out = mo.apply(read, mo.preview(read))
    assert out["done"]["files_added"] == 0
    assert any(x["why"] == "not in a library folder" for x in out["leftovers"])


# ---- safety -------------------------------------------------------------------


def _zip(tmp_path, entries: dict[str, bytes], name="x.zip") -> Path:
    p = tmp_path / name
    with zipfile.ZipFile(p, "w") as zf:
        for n, data in entries.items():
            zf.writestr(n, data)
    return p


@pytest.mark.parametrize(
    "bad", ["../evil/gamelist.xml", "/etc/gamelist.xml", "C:/x/gamelist.xml", "a/../../gamelist.xml"]
)
def test_a_zip_path_that_climbs_out_is_refused(tmp_path, bad):
    with pytest.raises(UnsafeFile, match="outside"):
        unpack(_zip(tmp_path, {bad: b"<gameList/>"}), tmp_path / "out", esde.wanted)
    assert not (tmp_path / "evil").exists()


def test_a_zip_link_is_refused(tmp_path):
    p = tmp_path / "link.zip"
    with zipfile.ZipFile(p, "w") as zf:
        info = zipfile.ZipInfo("gamelists/snes/gamelist.xml")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(UnsafeFile, match="link"):
        unpack(p, tmp_path / "out", esde.wanted)


def test_zip_limits_on_size_and_count(tmp_path):
    big = _zip(tmp_path, {"gamelists/snes/gamelist.xml": b"x" * 5000}, "big.zip")
    with pytest.raises(UnsafeFile, match="unpacks to more"):
        unpack(big, tmp_path / "o1", esde.wanted, max_total=1000)
    many = _zip(tmp_path, {f"gamelists/s{i}/gamelist.xml": b"<a/>" for i in range(5)}, "many.zip")
    with pytest.raises(UnsafeFile, match="more than 3"):
        unpack(many, tmp_path / "o2", esde.wanted, max_files=3)


def test_only_wanted_files_come_out(tmp_path):
    z = _zip(tmp_path, {"gamelists/snes/gamelist.xml": b"<a/>", "downloaded_media/snes/covers/a.png": b"png"})
    assert unpack(z, tmp_path / "out", esde.wanted) == 1
    assert not (tmp_path / "out" / "downloaded_media").exists()


def test_xml_with_a_doctype_is_refused(tmp_path):
    p = tmp_path / "gamelist.xml"
    p.write_text('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><gameList>&a;</gameList>')
    with pytest.raises(UnsafeFile, match="DOCTYPE"):
        read_entries(p, {"game"}, {"name"})


# ---- the page's routes -----------------------------------------------------------


def _zip_of(root: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for f in root.rglob("*"):
            if f.is_file():
                zf.write(f, f.relative_to(root.parent).as_posix())
    return buf.getvalue()


def test_upload_preview_confirm_and_the_upload_is_deleted(client, tmp_path, isolated_data_dir):
    _roms(isolated_data_dir / "library")
    blob = _zip_of(_esde(tmp_path))
    r = client.post("/api/moving-over/esde", files={"file": ("es-de.zip", blob, "application/zip")})
    assert r.status_code == 200, r.text
    mo.wait(10)
    job = client.get("/api/moving-over").json()["job"]
    assert job["phase"] == "preview"
    assert job["summary"]["new"] == 3 and job["summary"]["unknown"] == 1
    r = client.post("/api/moving-over/confirm", json={"monitor": True, "player": {"name": "Sam"}})
    assert r.status_code == 200
    mo.wait(10)
    job = client.get("/api/moving-over").json()["job"]
    assert job["phase"] == "done" and job["result"]["files_added"] == 2
    assert not any(mo.upload_dir().glob("*/upload.zip"))
    assert not any(p.is_dir() for p in mo.upload_dir().glob("*"))  # the copy is gone
    csv_text = client.get("/api/moving-over/leftovers.csv").text
    assert csv_text.startswith("title,system,what,value,why") and "0.8" in csv_text
    from arcadarr.services import backup

    # A backup before saving (on Postgres Arcadarr makes none: pg_dump's job).
    assert backup.list_backups() or backup.external_database()


def test_cancel_deletes_the_upload(client, tmp_path, isolated_data_dir):
    blob = _zip_of(_esde(tmp_path))
    client.post("/api/moving-over/esde", files={"file": ("es-de.zip", blob, "application/zip")})
    mo.wait(10)
    client.post("/api/moving-over/cancel")
    assert not any(p.is_dir() for p in mo.upload_dir().glob("*"))
    assert client.get("/api/moving-over").json()["job"] is None


def test_a_leftover_upload_is_deleted_at_start(isolated_data_dir):
    left = mo.upload_dir() / "abc"
    left.mkdir(parents=True)
    (left / "upload.zip").write_bytes(b"x")
    from fastapi.testclient import TestClient

    from arcadarr.main import create_app

    with TestClient(create_app()):
        pass
    assert not left.exists()


def test_leaving_exports_my_things(client, tmp_path, isolated_data_dir):
    read = _read(tmp_path, isolated_data_dir)
    mo.apply(read, mo.preview(read), player={"name": "Sam"})
    games = client.get("/api/moving-over/export.json").json()["games"]
    quest = next(g for g in games if g["name"] == "Made-Up Quest")
    assert quest["mark"] == "own" and quest["favourite"] is True
    assert quest["plays"][0]["play_count"] == 7 and "Couch Night" in quest["collections"]
    text = client.get("/api/moving-over/export.csv").text
    assert text.splitlines()[0].startswith("platform,name,mark,region,igdb_id")
