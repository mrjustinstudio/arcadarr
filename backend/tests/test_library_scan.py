"""Library scan: ROMs already on disk recorded where they are."""

from __future__ import annotations

import hashlib

import pytest
from sqlalchemy import select

from arcadarr import runtime_config, verification
from arcadarr.models import Edition, Game, GameStatus, VerificationStatus
from arcadarr.services import library_scan

TETRIS = b"tetris-rom-bytes" * 64


def _dat(header: str, games: list[tuple[str, str]]) -> str:
    body = "".join(
        f'<game name="{n}"><rom name="{n}.bin" size="1" crc="{sha[:8]}" sha1="{sha}"/></game>' for n, sha in games
    )
    return f'<?xml version="1.0"?><datafile><header><name>{header}</name></header>{body}</datafile>'


@pytest.fixture
def library(isolated_data_dir, client):
    dats = isolated_data_dir / "dats"
    (dats / "no-intro").mkdir(parents=True)
    (dats / "redump").mkdir(parents=True)
    (dats / "no-intro" / "gb.dat").write_text(
        _dat("Nintendo - Game Boy", [("Tetris (World) (Rev 1)", hashlib.sha1(TETRIS).hexdigest())]),
        encoding="utf-8",
    )
    (dats / "redump" / "psx.dat").write_text(
        _dat(
            "Sony - PlayStation",
            [("Final Fantasy VII (USA) (Disc 1)", "a" * 40), ("Final Fantasy VII (USA) (Disc 2)", "b" * 40)],
        ),
        encoding="utf-8",
    )
    verification.clear_cache()
    client.post("/api/system/dats/refresh")

    roms = isolated_data_dir / "library" / "ROMs"
    (roms / "gb").mkdir(parents=True)
    (roms / "gb" / "tetris.gb").write_bytes(TETRIS)  # named oddly: found by hash
    (roms / "gb" / "Pocket Homebrew (USA).gb").write_bytes(b"homebrew")
    (roms / "gb" / "readme.txt").write_text("not a rom")
    (roms / "psx" / "Final Fantasy VII").mkdir(parents=True)
    for d in (1, 2):
        (roms / "psx" / "Final Fantasy VII" / f"Final Fantasy VII (USA) (Disc {d}).chd").write_bytes(b"chd")
    (roms / "psx" / "Final Fantasy VII (USA).m3u").write_text("disc list")
    (roms / "media").mkdir()
    (roms / "ports").mkdir()
    runtime_config.set_value("library.root", str(roms))
    yield roms
    verification.clear_cache()


def _games(session):
    return {g.title: g for g in session.scalars(select(Game)).all()}


def test_scan_records_files_in_place(library, session):
    before = {p: p.read_bytes() for p in library.rglob("*") if p.is_file()}
    result = library_scan.run(library)

    assert result["added"] == 4
    assert result["verified"] == 1
    assert result["by_name"] == 2
    assert result["by_file_name"] == 1
    assert result["games_created"] == 3
    assert sorted(result["skipped_folders"]) == ["media", "ports"]

    games = _games(session)
    tetris = games["Tetris"]
    [ed] = tetris.editions
    assert ed.verification_status == VerificationStatus.VERIFIED_NOINTRO
    assert ed.region == "World" and ed.revision == "Rev 1"
    assert ed.file_path == str(library / "gb" / "tetris.gb")

    ff7 = games["Final Fantasy VII"]
    assert len(ff7.editions) == 2  # both discs, one game
    assert all(e.verification_status == VerificationStatus.UNVERIFIED for e in ff7.editions)

    homebrew = games["Pocket Homebrew"]
    assert homebrew.editions[0].region == "USA"

    # Added unmonitored, so nothing gets searched for or upgraded.
    assert all(not g.monitored and g.status == GameStatus.UNMONITORED for g in games.values())
    # Nothing in the library was touched.
    assert {p: p.read_bytes() for p in library.rglob("*") if p.is_file()} == before


def test_rescan_skips_known_files_and_picks_up_new_ones(library, session):
    library_scan.run(library)
    (library / "gb" / "Another Game (Japan).gb").write_bytes(b"new")
    again = library_scan.run(library)
    assert again["already_known"] == 4
    assert again["added"] == 1
    assert session.scalar(select(Edition).where(Edition.file_path.like("%Another Game%"))) is not None


def test_scan_limited_to_systems_and_monitor_option(library, session):
    result = library_scan.run(library, systems=["psx"], monitor=True)
    assert result["added"] == 2
    games = _games(session)
    assert set(games) == {"Final Fantasy VII"}
    assert games["Final Fantasy VII"].monitored is True
    assert games["Final Fantasy VII"].status == GameStatus.OWNED


def test_completeness_counts_scanned_games_as_owned(library, client):
    library_scan.run(library)
    items = {i["title"]: i for i in client.get("/api/platforms/gb/completeness").json()["items"]}
    assert items["Tetris"]["status"] == "owned"
    items = {i["title"]: i for i in client.get("/api/platforms/ps1/completeness").json()["items"]}
    assert items["Final Fantasy VII"]["status"] == "owned"


def test_scan_api(library, client):
    state = client.get("/api/import/library-scan").json()
    assert state["running"] is False
    assert state["scan_root"] == str(library.resolve())
    assert {a["folder"]: a["platform"] for a in state["available"]} == {"gb": "gb", "psx": "ps1"}
    assert state["unrecognised"] == ["media", "ports"]

    res = client.post("/api/import/library-scan", json={"systems": ["gb"]})
    assert res.status_code == 202
    library_scan.wait(30)
    state = client.get("/api/import/library-scan").json()
    assert state["running"] is False
    assert state["added"] == 2
    assert state["per_system"]["gb"]["added"] == 2


def test_folder_names():
    slugs = {"nes", "md", "ps1", "megacd", "pcengine", "saturn"}
    assert library_scan.folder_platform_slug("genesis", slugs) == "md"
    assert library_scan.folder_platform_slug("segacd", slugs) == "megacd"
    assert library_scan.folder_platform_slug("TG16", slugs) == "pcengine"
    assert library_scan.folder_platform_slug("saturn", slugs) == "saturn"
    assert library_scan.folder_platform_slug("ps1", slugs) == "ps1"
    assert library_scan.folder_platform_slug("mame", slugs) is None
    assert library_scan.folder_platform_slug("sega32x", slugs | {"32x"}) == "32x"
    assert library_scan.folder_platform_slug("n3ds-encrypted", slugs | {"3ds"}) == "3ds"
    assert library_scan.folder_platform_slug("vectrex", slugs | {"vectrex"}) == "vectrex"
    assert library_scan.folder_platform_slug("downloaded_media", slugs) is None


def test_arcadarrs_own_folder_names_scan_back_in(library, session):
    """A library Arcadarr filed itself ("Nintendo - Game Boy") is read back:
    after a move to a new server, say."""
    from arcadarr.models import Platform

    gb = session.scalar(select(Platform).where(Platform.slug == "gb"))
    folder = library / gb.folder_name
    folder.mkdir()
    (folder / "Fixture Quest (USA).gb").write_bytes(b"rom")
    pairs, skipped = library_scan.plan(library, {"gb"}, library_scan.own_folder_names([gb]))
    assert (gb.folder_name, "gb") in pairs and gb.folder_name not in skipped
    # Without the names, the same folder is skipped (as before this fix).
    assert gb.folder_name in library_scan.plan(library, {"gb"})[1]
    library_scan.run(library)
    assert library_scan.state()["per_system"][gb.folder_name]["added"] == 1


def test_arcade_sets_skipped_and_disk_files_share_a_game(library, session):
    (library / "arcade").mkdir()
    (library / "arcade" / "sf2.zip").write_bytes(b"zip")
    (library / "neogeo").mkdir()
    (library / "neogeo" / "mslug.zip").write_bytes(b"zip")
    (library / "amiga").mkdir()
    for d in (1, 2):
        (library / "amiga" / f"In the Dead of the Night_Disk{d}.adf").write_bytes(b"adf")
    (library / "amiga" / "Slipped Disc.adf").write_bytes(b"adf")

    result = library_scan.run(library)

    # MAME short names would make games called "sf2": those folders are left out.
    assert {"arcade", "neogeo"} <= set(result["skipped_folders"])
    games = _games(session)
    assert "sf2" not in games and "mslug" not in games
    assert len(games["In the Dead of the Night"].editions) == 2
    assert "Slipped Disc" in games
