"""Box art for scanned games from an ES-DE media folder beside the library,
and the screenshots that stand in for it."""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest
from sqlalchemy import select

from arcadarr import security
from arcadarr.models import Game
from arcadarr.services import library_scan, local_media, online_art

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


@pytest.fixture
def library(isolated_data_dir, client):
    lib = isolated_data_dir / "library"
    roms = lib / "ROMs"
    (roms / "gb").mkdir(parents=True)
    (roms / "gb" / "Pocket Homebrew (USA).gb").write_bytes(b"homebrew")
    (roms / "gb" / "No Art Here (USA).gb").write_bytes(b"other")
    (roms / "psx" / "Final Fantasy VII").mkdir(parents=True)
    for d in (1, 2):
        (roms / "psx" / "Final Fantasy VII" / f"Final Fantasy VII (USA) (Disc {d}).chd").write_bytes(b"chd")
    (roms / "psx" / "Final Fantasy VII (USA).m3u").write_text("disc list")

    media = lib / "ES-DE" / "downloaded_media"
    (media / "gb" / "covers").mkdir(parents=True)
    (media / "gb" / "covers" / "Pocket Homebrew (USA).png").write_bytes(PNG)
    (media / "gb" / "3dboxes").mkdir(parents=True)
    (media / "gb" / "3dboxes" / "Pocket Homebrew (USA).png").write_bytes(b"3d box, not used")
    (media / "gb" / "screenshots").mkdir(parents=True)
    (media / "gb" / "screenshots" / "No Art Here (USA).png").write_bytes(PNG)  # not box art
    (media / "psx" / "3dboxes").mkdir(parents=True)
    (media / "psx" / "3dboxes" / "Final Fantasy VII (USA).jpg").write_bytes(JPG)
    yield roms


def _games(session):
    session.expire_all()
    return {g.title: g for g in session.scalars(select(Game)).all()}


def test_scan_links_es_de_box_art_and_the_cover_route_serves_it(library, client, session):
    library_scan.run(library)
    games = _games(session)
    homebrew, ff7, none = games["Pocket Homebrew"], games["Final Fantasy VII"], games["No Art Here"]
    # A flat cover beats a 3D box; a 3D box is used when there's no cover;
    # screenshots are never box art.
    assert homebrew.local_cover_path.endswith("Pocket Homebrew (USA).png")
    assert "covers" in homebrew.local_cover_path
    assert ff7.local_cover_path.endswith("Final Fantasy VII (USA).jpg")
    assert none.local_cover_path is None

    r = client.get(f"/api/games/{homebrew.id}/cover")
    assert r.status_code == 200
    assert r.content == PNG
    assert r.headers["content-type"] == "image/png"
    assert client.get(f"/api/games/{ff7.id}/cover").content == JPG
    assert client.get(f"/api/games/{none.id}/cover").status_code == 404

    listed = {g["title"]: g for g in client.get("/api/games?limit=50").json()}
    assert listed["Pocket Homebrew"]["has_cover"] is True
    assert listed["Final Fantasy VII"]["has_cover"] is True
    assert listed["No Art Here"]["has_cover"] is False
    assert "local_cover_path" not in listed["Pocket Homebrew"]  # the path stays on the server


def test_a_burst_of_cover_requests_never_stalls(library, client, session):
    """A page of game cards asks for dozens of covers at once. Live on
    Dec 12, each request kept a database connection until its session was
    closed on another worker thread; with fewer connections than threads,
    every request waited for the 30 s pool timeout and most failed."""
    library_scan.run(library)
    homebrew = _games(session)["Pocket Homebrew"]

    async def burst():
        transport = httpx.ASGITransport(app=client.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://arcadarr.test") as ac:
            asks = [ac.get(f"/api/games/{homebrew.id}/cover") for _ in range(120)]
            return await asyncio.wait_for(asyncio.gather(*asks), timeout=25)

    started = time.monotonic()
    replies = asyncio.run(burst())
    assert {r.status_code for r in replies} == {200}
    assert time.monotonic() - started < 20


def test_link_all_is_repeatable_and_finds_new_art(library, session):
    library_scan.run(library)
    media = library.parent / "ES-DE" / "downloaded_media"
    (media / "gb" / "covers" / "NO ART HERE (USA).PNG").write_bytes(PNG)  # case differs
    out = local_media.link_all()
    assert out["linked"] == 1
    assert out["games"] == 1  # only the game still without art was looked at
    assert _games(session)["No Art Here"].local_cover_path.endswith("NO ART HERE (USA).PNG")
    assert local_media.link_all()["games"] == 0


def test_no_media_folder_changes_nothing(isolated_data_dir, client, session):
    roms = isolated_data_dir / "library" / "ROMs" / "gb"
    roms.mkdir(parents=True)
    (roms / "Pocket Homebrew (USA).gb").write_bytes(b"homebrew")
    library_scan.run(roms.parent)
    assert local_media.link_all() == {
        "media_root": None, "games": 0, "linked": 0, "screenshots": 0, "seconds": 0.0,
    }
    assert _games(session)["Pocket Homebrew"].local_cover_path is None


def test_media_dir_setting_wins(isolated_data_dir, monkeypatch, library):
    elsewhere = isolated_data_dir / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setattr(local_media.settings, "media_dir", elsewhere)
    assert local_media.media_root() == elsewhere


def test_library_set_only_in_settings_still_gets_art(library, client, session, monkeypatch):
    from arcadarr import runtime_config

    monkeypatch.setattr(local_media.settings, "library_dir", None)
    runtime_config.set_value("library.root", str(library))
    library_scan.run(library)
    homebrew = _games(session)["Pocket Homebrew"]
    assert homebrew.local_cover_path
    assert client.get(f"/api/games/{homebrew.id}/cover").content == PNG


def test_cover_route_never_serves_files_outside_the_library(
    isolated_data_dir, client, session, sample_platform
):
    secret = isolated_data_dir / "outside.png"
    secret.write_bytes(PNG)
    g = Game(title="Sneaky", slug="sneaky", platform_id=sample_platform.id, local_cover_path=str(secret))
    session.add(g)
    session.commit()
    assert client.get(f"/api/games/{g.id}/cover").status_code == 404
    assert local_media.safe_cover(str(secret)) is None
    assert local_media.safe_cover(str(isolated_data_dir / "library" / "x.txt")) is None


def test_find_uses_the_path_inside_the_system_folder(tmp_path):
    media = tmp_path / "downloaded_media"
    (media / "psx" / "covers" / "Sub").mkdir(parents=True)
    (media / "psx" / "covers" / "Sub" / "Dr. Game (USA).png").write_bytes(PNG)
    index = local_media.MediaIndex(media)
    expected = media / "psx" / "covers" / "Sub" / "Dr. Game (USA).png"
    assert index.find("/library/ROMs/psx/Sub/Dr. Game (USA).chd") == expected
    assert index.find("/library/ROMs/psx/Dr. Game (USA).chd") is None
    assert index.find("/library/ROMs/snes/Dr. Game (USA).sfc") is None


def test_a_folder_es_de_shows_as_one_game_uses_the_folder_name(tmp_path):
    media = tmp_path / "downloaded_media"
    (media / "amiga" / "covers").mkdir(parents=True)
    (media / "amiga" / "covers" / "'Allo 'Allo! Cartoon Fun!.png").write_bytes(PNG)
    index = local_media.MediaIndex(media)
    hit = index.find("/library/ROMs/amiga/'Allo 'Allo! Cartoon Fun!.m3u/'Allo 'Allo! Cartoon Fun!_Disk2.adf")
    assert hit == media / "amiga" / "covers" / "'Allo 'Allo! Cartoon Fun!.png"


# ---------- screenshots for games without box art ----------


def _put(library, kind, name, system="gb", body=PNG):
    path = library.parent / "ES-DE" / "downloaded_media" / system / kind / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path


def _listed(client, title):
    return next(g for g in client.get("/api/games?limit=50").json() if g["title"] == title)


def test_a_game_without_a_cover_shows_its_title_screen_or_else_a_screenshot(library, client, session):
    library_scan.run(library)
    shown = _listed(client, "No Art Here")
    assert (shown["has_cover"], shown["has_screenshot"], shown["cover_url"]) == (False, True, None)
    assert "screenshot_path" not in shown  # the path stays on the server
    r = client.get(f"/api/games/{shown['id']}/screenshot")
    assert (r.status_code, r.content, r.headers["content-type"]) == (200, PNG, "image/png")

    _put(library, "miximages", "No Art Here (USA).png", body=b"several in one")
    title = _put(library, "titlescreens", "No Art Here (USA).jpg", body=JPG)
    assert local_media.link_all()["screenshots"] == 1
    assert _games(session)["No Art Here"].screenshot_path == str(title)
    assert client.get(f"/api/games/{shown['id']}/screenshot").content == JPG

    # A game with a cover has no use for its screenshot.
    _put(library, "screenshots", "Pocket Homebrew (USA).png")
    local_media.link_all()
    assert _listed(client, "Pocket Homebrew")["has_screenshot"] is False


def test_any_file_of_a_game_can_have_its_title_screen(tmp_path):
    media = tmp_path / "downloaded_media"
    for kind, name in (("screenshots", "Frogger (1).png"), ("titlescreens", "Frogger (2).png")):
        (media / "c64" / kind).mkdir(parents=True)
        (media / "c64" / kind / name).write_bytes(PNG)
    files = ["/library/ROMs/c64/Frogger (1).d64", "/library/ROMs/c64/Frogger (2).t64"]
    shot = local_media._stand_in(local_media.MediaIndex(media), files, None)
    assert shot == str(media / "c64" / "titlescreens" / "Frogger (2).png")


def test_a_screenshot_never_counts_as_box_art(library, client, session):
    library_scan.run(library)
    g = _games(session)["No Art Here"]
    assert g.has_screenshot and not g.has_cover
    assert client.get(f"/api/games/{g.id}/cover").status_code == 404
    from arcadarr.api import couch

    assert couch._cover(g) is None  # RetroCouch shows its own card
    status = client.get("/api/metadata/box-art").json()
    assert (status["missing"], status["screenshots"], status["unchecked"]) == (1, 1, 1)


def test_a_cover_that_arrives_later_replaces_the_screenshot(library, client, session):
    library_scan.run(library)
    _put(library, "covers", "No Art Here (USA).png", body=PNG + b"the box")
    out = local_media.link_all()
    assert (out["linked"], out["screenshots"]) == (1, 0)
    shown = _listed(client, "No Art Here")
    assert (shown["has_cover"], shown["has_screenshot"]) == (True, False)
    assert client.get(f"/api/games/{shown['id']}/cover").content == PNG + b"the box"
    assert online_art.counts() == {"missing": 0, "screenshots": 0, "unchecked": 0}


@pytest.mark.parametrize(
    ("rom", "picture"),
    [
        ("Sub/Deep/Game (12).d64", "Sub/Deep/Game (12).png"),  # the folders repeated
        ("Sub/Deep/Game (12).d64", "Game (12).png"),  # or only the file's name
        ("Sub/Deep/Game (12).d64", "GAME (12).PNG"),
        ("Sub/Game (Disk 1).d64", "Game (Disk 1).png"),
        ("Game (12).m3u/GAMEA.D64", "Game (12).png"),
    ],
)
def test_screenshots_are_matched_by_the_files_place_or_name(tmp_path, rom, picture):
    media = tmp_path / "downloaded_media"
    path = media / "c64" / "screenshots" / picture
    path.parent.mkdir(parents=True)
    path.write_bytes(PNG)
    index = local_media.MediaIndex(media)
    assert index.find(f"/library/ROMs/c64/{rom}", ("screenshots",)) == path
    assert index.find(f"/library/ROMs/c64/{rom}") is None  # not box art
    assert index.find("/library/ROMs/c64/Sub/Deep/Other (12).d64", ("screenshots",)) is None


def test_a_screenshot_that_is_gone_is_forgotten_but_not_over_a_bad_read(library, session, monkeypatch):
    library_scan.run(library)
    shot = _games(session)["No Art Here"].screenshot_path
    walk = local_media.os.walk

    def broken(top, onerror=None):
        if str(top).endswith("screenshots"):
            onerror(PermissionError(13, "Permission denied", str(top)))
            return iter(())
        return walk(top, onerror=onerror)

    monkeypatch.setattr(local_media.os, "walk", broken)
    assert local_media.link_all()["screenshots"] == 1
    assert _games(session)["No Art Here"].screenshot_path == shot
    monkeypatch.setattr(local_media.os, "walk", walk)
    local_media.Path(shot).unlink()
    assert local_media.link_all()["screenshots"] == 0
    assert _games(session)["No Art Here"].screenshot_path is None


def test_each_folder_is_listed_once_and_never_by_a_page(library, client, session, monkeypatch):
    for n in range(30):
        (library / "gb" / f"Plain {n} (USA).gb").write_bytes(b"%d" % n)
        _put(library, "screenshots", f"Plain {n} (USA).png")
    library_scan.run(library)
    listed = []
    walk = local_media.os.walk
    monkeypatch.setattr(
        local_media.os, "walk", lambda top, **kw: (listed.append(str(top)), walk(top, **kw))[1]
    )
    assert local_media.link_all()["screenshots"] == 31
    assert len(listed) == len(set(listed)) == 4  # covers, 3dboxes, titlescreens, screenshots
    listed.clear()
    games = client.get("/api/games?limit=50").json()
    shown = [g["id"] for g in games if g["has_screenshot"]]
    assert {client.get(f"/api/games/{i}/screenshot").status_code for i in shown} == {200}
    assert listed == []


def test_screenshots_come_only_from_the_media_folder(
    library, isolated_data_dir, client, session, sample_platform, monkeypatch
):
    media = library.parent / "ES-DE" / "downloaded_media"
    places = {
        "outside": isolated_data_dir / "outside.png",
        "elsewhere in the library": library / "gb" / "manual.png",
        "through dots": media / "gb" / ".." / ".." / ".." / "ROMs" / "gb" / "manual.png",
        "a folder with a similar name": library.parent / "ES-DE" / "downloaded_media_old" / "x.png",
        "not a picture": media / "gb" / "screenshots" / "notes.txt",
        "gone": media / "gb" / "screenshots" / "gone.png",
    }
    for why, path in places.items():
        if why not in ("through dots", "gone"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(PNG)
        g = Game(title=why, slug=why, platform_id=sample_platform.id, screenshot_path=str(path))
        session.add(g)
        session.commit()
        assert client.get(f"/api/games/{g.id}/screenshot").status_code == 404, why
    assert client.get("/api/games/999999/screenshot").status_code == 404

    good = str(media / "gb" / "screenshots" / "No Art Here (USA).png")
    assert local_media.safe_screenshot(good) is not None
    monkeypatch.setattr(local_media.settings, "media_dir", media / "psx")  # set: only that folder
    assert local_media.safe_screenshot(good) is None


def test_screenshots_need_the_same_sign_in_as_covers(library, client, session):
    library_scan.run(library)
    g = _games(session)["No Art Here"]
    security.set_password("correctpassword")
    security.set_auth_required(True)
    for kind in ("cover", "screenshot"):
        assert client.get(f"/api/games/{g.id}/{kind}").status_code == 401

    from arcadarr.middleware import _EXEMPT_GET

    # A page asks for dozens at once, so neither uses up the visitor's allowance.
    assert _EXEMPT_GET.match("/api/games/12/cover") and _EXEMPT_GET.match("/api/games/12/screenshot")
    assert not _EXEMPT_GET.match("/api/games/12/screenshot/more")


def test_new_pictures_are_found_every_few_hours(monkeypatch):
    waits, looks = [], []

    async def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 3:
            raise asyncio.CancelledError

    monkeypatch.setattr(local_media.asyncio, "sleep", sleep)
    monkeypatch.setattr(local_media, "link_all_safely", lambda: looks.append(1))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(local_media.watch())
    assert (waits, len(looks)) == ([6 * 3600] * 3, 2)
