"""Moving over from LaunchBox, with made-up Data files and ROMs."""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import select

from arcadarr.db import SessionLocal
from arcadarr.models import Collection, CouchPlay, CouchProfile, Game, collection_game
from arcadarr.services import moving_over as mo
from arcadarr.services.moving_over import launchbox
from arcadarr.services.moving_over.safe_files import UnsafeFile

PLATFORM = """<?xml version="1.0" standalone="yes"?>
<LaunchBox>
  <Game>
    <ID>11111111-aaaa-bbbb-cccc-000000000001</ID>
    <Title>Made-Up Quest</Title>
    <Platform>Super Nintendo Entertainment System</Platform>
    <ApplicationPath>Games\\Super Nintendo Entertainment System\\Made-Up Quest (USA).sfc</ApplicationPath>
    <Favorite>true</Favorite>
    <PlayCount>4</PlayCount>
    <PlayTime>3600</PlayTime>
    <LastPlayedDate>2024-12-24T15:30:00.1234567-05:00</LastPlayedDate>
    <StarRating>5</StarRating>
    <CommunityStarRating>4.2</CommunityStarRating>
    <Notes>my notes</Notes>
  </Game>
  <Game>
    <ID>11111111-aaaa-bbbb-cccc-000000000002</ID>
    <Title>Pretend Racer</Title>
    <Platform>Super Nintendo Entertainment System</Platform>
    <ApplicationPath>D:\\ROMs\\snes\\Pretend Racer (Europe).sfc</ApplicationPath>
    <Hide>true</Hide>
  </Game>
  <Game>
    <ID>11111111-aaaa-bbbb-cccc-000000000003</ID>
    <Title>Odd One</Title>
    <Platform>Made-Up Console 9000</Platform>
  </Game>
</LaunchBox>
"""

PLAYLIST = """<?xml version="1.0" standalone="yes"?>
<LaunchBox>
  <Playlist><PlaylistId>p1</PlaylistId><Name>Couch Night</Name></Playlist>
  <PlaylistGame><GameId>11111111-AAAA-BBBB-CCCC-000000000001</GameId><GameTitle>Made-Up Quest</GameTitle></PlaylistGame>
  <PlaylistGame><GameId>99999999-0000-0000-0000-000000000000</GameId><GameTitle>Gone Game</GameTitle>
    <GamePlatform>Nintendo 64</GamePlatform></PlaylistGame>
</LaunchBox>
"""


@pytest.fixture(autouse=True)
def _fresh(sample_platform):
    mo.reset_for_tests()
    yield
    mo.reset_for_tests()


def _launchbox(tmp_path: Path) -> Path:
    root = tmp_path / "LaunchBox"
    (root / "Data" / "Platforms").mkdir(parents=True)
    (root / "Data" / "Playlists").mkdir()
    (root / "Data" / "Platforms" / "Super Nintendo Entertainment System.xml").write_text(
        PLATFORM, encoding="utf-8"
    )
    (root / "Data" / "Playlists" / "Couch Night.xml").write_text(PLAYLIST, encoding="utf-8")
    return root


def _files(library: Path) -> None:
    lb_games = library / "Games" / "Super Nintendo Entertainment System"
    lb_games.mkdir(parents=True)
    (lb_games / "Made-Up Quest (USA).sfc").write_bytes(b"made up rom one")
    (library / "snes").mkdir()
    (library / "snes" / "Pretend Racer (Europe).sfc").write_bytes(b"made up rom two")


def _read(tmp_path, library: Path) -> mo.Read:
    _files(library)
    # LaunchBox's folder as Arcadarr sees it is the library here, so the
    # relative path lands in a library folder.
    return launchbox.read(
        _launchbox(tmp_path), launchbox_dir=str(library), rom_dir=str(library), their_rom_dir="D:\\ROMs"
    )


def test_reads_games_paths_favourites_plays_and_playlists(tmp_path, isolated_data_dir):
    library = isolated_data_dir / "library"
    r = _read(tmp_path, library)
    by = {f.title: f for f in r.games}
    quest = by["Made-Up Quest"]
    assert quest.system == "snes"
    assert quest.path == os.path.normpath(
        str(library / "Games" / "Super Nintendo Entertainment System" / "Made-Up Quest (USA).sfc")
    )
    assert quest.favourite and quest.play_count == 4 and quest.seconds_played == 3600
    assert quest.last_played.year == 2024 and quest.last_played.hour == 15
    assert quest.collections == ["Couch Night"]  # GameId matched without caring about case
    assert quest.not_brought == {"star rating": "5", "notes": "my notes"}  # not the community one
    racer = by["Pretend Racer"]
    assert racer.path == os.path.normpath(
        str(library / "snes" / "Pretend Racer (Europe).sfc")
    )  # D:\ROMs swapped
    assert racer.not_brought == {"hidden": "true"}
    assert by["Odd One"].system is None
    assert any(x.title == "Gone Game" and "not in the game list" in x.why for x in r.leftovers)


def test_confirm_and_repeat(tmp_path, isolated_data_dir):
    read = _read(tmp_path, isolated_data_dir / "library")
    out = mo.apply(read, mo.preview(read), player={"name": "Sam"})
    assert out["done"]["files_added"] == 2
    with SessionLocal() as s:
        quest = s.scalar(select(Game).where(Game.title == "Made-Up Quest"))
        names = {
            c.name
            for c in s.scalars(
                select(Collection).join(collection_game).where(collection_game.c.game_id == quest.id)
            )
        }
        assert names == {"Couch Night", "Favourites"}
        sam = s.scalar(select(CouchProfile).where(CouchProfile.name == "Sam"))
        play = s.get(CouchPlay, (sam.id, quest.id))
        assert (play.play_count, play.seconds_played) == (4, 3600)
    again = mo.apply(read, mo.preview(read), player={"name": "Sam"})
    assert again["done"]["games_added"] == again["done"]["files_added"] == again["done"]["collections"] == 0


def test_a_windows_path_without_the_swap_is_listed(tmp_path, isolated_data_dir):
    library = isolated_data_dir / "library"
    _files(library)
    r = launchbox.read(_launchbox(tmp_path), launchbox_dir=str(library))
    racer = next(f for f in r.games if f.title == "Pretend Racer")
    if os.sep == "/":
        assert racer.path is None
        assert any("as LaunchBox saw it" in x.why for x in r.leftovers)


def test_no_platforms_folder_says_so(tmp_path):
    with pytest.raises(UnsafeFile, match="No Platforms folder"):
        launchbox.read(tmp_path, launchbox_dir=None)


def test_upload_reads_only_the_data_xml(client, tmp_path, isolated_data_dir):
    library = isolated_data_dir / "library"
    _files(library)
    root = _launchbox(tmp_path)
    (root / "Images").mkdir()
    (root / "Images" / "big.png").write_bytes(b"x" * 1000)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for f in root.rglob("*"):
            if f.is_file():
                zf.write(f, f.relative_to(root.parent).as_posix())
    r = client.post(
        "/api/moving-over/launchbox",
        files={"file": ("lb.zip", buf.getvalue(), "application/zip")},
        data={"launchbox_dir": str(library), "their_rom_dir": "D:\\ROMs", "rom_dir": str(library)},
    )
    assert r.status_code == 200, r.text
    mo.wait(10)
    job = client.get("/api/moving-over").json()["job"]
    assert job["phase"] == "preview", job.get("message")
    assert job["summary"]["new"] == 2 and job["summary"]["unknown"] == 1
    assert not list(mo.upload_dir().rglob("big.png"))
