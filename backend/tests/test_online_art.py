"""Box art from IGDB for games ES-DE's media folder didn't have."""

from __future__ import annotations

import csv
import logging
import re
import time
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from arcadarr import runtime_config
from arcadarr.config import settings
from arcadarr.metadata import igdb as igdb_api
from arcadarr.metadata.igdb import CLIENT_ID_KEY, CLIENT_SECRET_KEY, IGDBProvider
from arcadarr.models import Edition, Game, Platform
from arcadarr.services import covers, name_match, online_art
from arcadarr.services.seed import seed_platforms

C64, ATARI, ZX, DOS = 15, 65, 26, 13


class FakeIgdb:
    """Answers like IGDB's /v4/games: rows by id, at most 500 a time, with
    only the fields asked for and nothing for the ones a game lacks. A field
    it doesn't know refuses the whole question with HTTP 400."""

    def __init__(self):
        self.games: dict[int, list[dict]] = {}
        self.asked: list[str] = []
        self.unknown: set[str] = set()
        self.fail: list[int] = []  # HTTP codes to answer with first

    def add(self, platform, name, *others, image="auto", **more):
        row = {"id": sum(map(len, self.games.values())) + 1, "name": name, **more}
        if others:
            row["alternative_names"] = [{"id": 900 + i, "name": o} for i, o in enumerate(others)]
        if image:
            row["cover"] = {
                "id": 70_000 + row["id"],
                "image_id": f"co{row['id']}" if image == "auto" else image,
            }
        self.games.setdefault(platform, []).append(row)
        return row

    def error(self, code, text="[]"):
        request = httpx.Request("POST", "https://api.igdb.com/v4/games")
        raise httpx.HTTPStatusError(
            "no", request=request, response=httpx.Response(code, request=request, text=text)
        )

    def post(self, endpoint, body):
        assert endpoint == "/games"
        self.asked.append(body)
        if self.fail:
            self.error(self.fail.pop(0))
        m = re.fullmatch(
            r"fields ([\w.,]+); where id > (\d+) & \(platforms = \(([\d,]+)\)\); sort id asc; limit (\d+);", body
        )
        assert m, body
        fields = m[1].split(",")
        if self.unknown & set(fields):
            self.error(400, '[{"title": "Syntax Error", "status": 400, "cause": "Invalid field name"}]')
        limit = int(m[4])
        assert limit <= 500
        rows = [r for p in m[3].split(",") for r in self.games.get(int(p), []) if r["id"] > int(m[2])]
        tops = {f.split(".")[0] for f in fields} | {"id"}
        return [
            {k: v for k, v in r.items() if k in tops} for r in sorted(rows, key=lambda r: r["id"])[:limit]
        ]


@pytest.fixture
def igdb(monkeypatch):
    seed_platforms()
    runtime_config.set_value(CLIENT_ID_KEY, "test-client")
    runtime_config.set_value(CLIENT_SECRET_KEY, "test-secret")
    monkeypatch.setattr(igdb_api, "GAP_SECONDS", 0)
    monkeypatch.setattr(igdb_api, "RETRY_WAITS", (0, 0, 0))
    fake = FakeIgdb()
    monkeypatch.setattr(IGDBProvider, "_post", lambda self, endpoint, body: fake.post(endpoint, body))
    fake.saved = []

    def download(game_id, url):
        fake.saved.append((game_id, url))
        path = covers.covers_dir() / f"{game_id}.jpg"
        path.write_bytes(b"\xff\xd8\xff\xe0jpg")
        return path

    monkeypatch.setattr(covers, "download_cover", download)
    return fake


def _game(session, title, slug, file=None, **kw):
    platform = session.scalar(select(Platform).where(Platform.slug == slug))
    g = Game(title=title, slug=title.lower().replace(" ", "-"), platform_id=platform.id, **kw)
    session.add(g)
    session.commit()
    if file:
        session.add(Edition(game_id=g.id, file_path=file))
        session.commit()
    return g


def _url(session, game):
    session.expire_all()
    return session.get(Game, game.id).cover_url


def test_covers_for_games_with_the_same_name_on_the_same_system(igdb, client, session):
    ninja = _game(session, "Last Ninja, The", "c64")
    elsewhere = _game(session, "Boulder Dash", "atari800")
    elite = _game(session, "Elite", "zx")
    german = _game(session, "Kaiser", "c64")
    bare = _game(session, "Uridium", "c64")
    has_art = _game(session, "Pac-Man", "c64", local_cover_path="/library/ES-DE/x.png")
    igdb.add(C64, "Boulder Dash")  # another system's
    igdb.add(C64, "The Last Ninja", image="co_ninja".replace("_", ""))
    igdb.add(C64, "Emperor", "Kaiser", image="cokaiser")
    igdb.add(C64, "Uridium", image=None)
    igdb.add(C64, "Pac-Man")
    igdb.add(ATARI, "Boulder Dash II")
    igdb.add(ZX, "Elite Dangerous")  # close isn't enough

    out = online_art.run()

    assert out["error"] is None and out["warning"] is None
    assert (out["total"], out["checked"], out["found"]) == (5, 5, 2)  # the one with art isn't looked up
    assert _url(session, ninja).endswith("/t_cover_big/coninja.jpg")
    assert _url(session, german).endswith("/cokaiser.jpg")
    assert [_url(session, g) for g in (elsewhere, elite, bare, has_art)] == [None] * 4
    assert session.get(Game, has_art.id).online_art_checked_at is None
    # One question per system, not one per game.
    assert len(igdb.asked) == 3

    r = client.get(f"/api/games/{ninja.id}/cover")
    assert r.status_code == 200 and r.content.startswith(b"\xff\xd8")
    listed = {g["title"]: g for g in client.get("/api/games?limit=50").json()}
    assert listed["Last Ninja, The"]["has_cover"] is True
    assert listed["Elite"]["has_cover"] is False

    # Looked-up games are skipped next time unless asked to try again, and
    # covers that are there stay.
    assert online_art.run()["total"] == 0
    igdb.add(ZX, "Elite", image="coelite")
    igdb.saved.clear()
    again = online_art.run(retry=True)
    assert (again["total"], again["found"]) == (3, 1)
    assert _url(session, elite).endswith("/coelite.jpg")
    assert [gid for gid, _ in igdb.saved] == [elite.id]


def test_a_long_list_is_read_page_by_page(igdb, session):
    last = _game(session, "Zzap", "c64")
    for i in range(1204):
        igdb.add(C64, f"Some Game {i}")
    igdb.add(C64, "Zzap", image="colast")

    assert online_art.run()["found"] == 1
    assert _url(session, last).endswith("/colast.jpg")
    assert [re.search(r"id > (\d+)", q)[1] for q in igdb.asked] == ["0", "500", "1000"]


def test_the_year_in_the_files_name_tells_two_games_apart(igdb, session):
    def on(year):
        return {
            "release_dates": [
                {"id": 1, "date": int(datetime(year, 1, 1, tzinfo=UTC).timestamp()), "platform": ZX}
            ]
        }

    old = _game(session, "Turmoil", "zx", file="/library/zxspectrum/Turmoil (1984)(Bug-Byte).tzx")
    unsure = _game(session, "Chess", "zx", file="/library/zxspectrum/Chess.tzx")
    igdb.add(ZX, "Turmoil", image="co1991", **on(1991))
    igdb.add(ZX, "Turmoil", image="co1984", **on(1984))
    igdb.add(ZX, "Chess", **on(1982))
    igdb.add(ZX, "Chess", **on(1985))

    online_art.run()

    assert _url(session, old).endswith("/co1984.jpg")
    assert _url(session, unsure) is None  # no cover rather than a wrong one


def test_finding_nothing_at_all_is_a_warning_not_a_success(igdb, client, session, caplog):
    """The run of 12 December: 20,082 games, no covers, no word about it."""
    for i in range(online_art.LARGE):
        _game(session, f"Game {i}", "c64")
    igdb.add(C64, "Something Else")

    with caplog.at_level(logging.WARNING, logger="arcadarr.services.online_art"):
        out = online_art.run()

    assert (out["found"], out["error"]) == (0, None)
    assert "No covers found for any of 100 games" in out["warning"]
    assert "None of Commodore 64's 100 games matched IGDB's 1." in caplog.text
    assert client.get("/api/metadata/box-art").json()["warning"] == out["warning"]
    # They weren't really looked up, so the next run takes them again.
    assert online_art.counts() == {"missing": 100, "screenshots": 0, "unchecked": 100}


def test_leftovers_igdb_doesnt_have_are_no_reason_to_warn(igdb, session):
    """Trying again after a good run: what's left is mostly home-made."""
    for i in range(online_art.LARGE):
        _game(session, f"Homebrew {i}", "c64")
    _game(session, "Elite", "c64", cover_url="https://images.igdb.com/x.jpg")
    igdb.add(C64, "Elite")
    out = online_art.run(retry=True)
    assert (out["total"], out["found"], out["warning"]) == (100, 0, None)
    assert online_art.counts() == {"missing": 100, "screenshots": 0, "unchecked": 0}


def test_a_system_igdb_says_nothing_about_is_tried_again(igdb, session, caplog):
    _game(session, "Elite", "zx")
    ninja = _game(session, "The Last Ninja", "c64")
    igdb.add(C64, "The Last Ninja")

    out = online_art.run()

    assert out["warning"] == "IGDB gave no games at all for ZX Spectrum."
    assert "IGDB gave no games at all for ZX Spectrum." in caplog.text
    assert _url(session, ninja) is not None
    assert online_art.counts() == {"missing": 1, "screenshots": 0, "unchecked": 1}


def test_games_looked_up_with_older_rules_are_looked_up_again(igdb, session, monkeypatch):
    """What the broken run left behind: every game marked, none with a cover."""
    when = datetime(2026, 12, 12, 15, 30)
    ninja = _game(session, "The Last Ninja", "c64", online_art_checked_at=when)
    kept = _game(
        session, "Elite", "c64", online_art_checked_at=when, cover_url="https://images.igdb.com/x.jpg"
    )
    igdb.add(C64, "The Last Ninja", image="coninja")
    igdb.add(C64, "Elite", image="coother")
    assert online_art.counts()["unchecked"] == 0

    # Even with the automatic lookups off, Settings counts them again.
    monkeypatch.setattr(settings, "box_art_auto", False)
    assert online_art.start(auto=True) is False
    assert online_art.counts() == {"missing": 1, "screenshots": 0, "unchecked": 1}

    assert online_art.run()["found"] == 1
    assert _url(session, ninja).endswith("/coninja.jpg")
    assert _url(session, kept) == "https://images.igdb.com/x.jpg"
    # Only once: the next start leaves them alone.
    _game(session, "Homebrew", "c64", online_art_checked_at=when)
    online_art.start(auto=True)
    assert online_art.counts() == {"missing": 1, "screenshots": 0, "unchecked": 0}


def _older_rules():
    runtime_config.set_value(online_art.VERSION_KEY, name_match.MATCH_VERSION - 1)


def test_covers_found_with_older_rules_are_compared_again(igdb, session, monkeypatch):
    """Newer rules take away their own wrong covers, and nobody else's."""
    when = datetime(2026, 12, 16, 15, 0)
    prefix = online_art.COVERS

    def had(title, image, **kw):
        url = image if image.startswith("/") else f"{prefix}{image}.jpg"
        g = _game(session, title, "c64", **{"online_art_checked_at": when, "cover_url": url, **kw})
        covers.download_cover(g.id, url)
        return g

    boss = had("Boss", "cosoccer")  # only another name of Soccer Boss
    good = had("Tower Toppler", "conebulus")
    renewed = had("Uridium", "coolder")  # IGDB has another picture for it now
    gone = had("Nogard", "conogard")  # IGDB doesn't list it any more
    added = had("Big Boss", "cosoccer", online_art_checked_at=None)  # not found here
    chosen = had("Boss Man", "cosoccer", igdb_id=7)  # came with its metadata
    own = had("Boss Rush", "/api/games/1/cover")  # uploaded
    folder = had("Boss Fight", "cosoccer", local_cover_path="/library/ES-DE/x.png")
    igdb.add(C64, "Soccer Boss", "Boss", "Big Boss", "Boss Man", "Boss Rush", "Boss Fight", image="cosoccer")
    igdb.add(C64, "Nebulus", "Tower Toppler", image="conebulus")
    igdb.add(C64, "Uridium", image="conewer")
    igdb.saved.clear()
    _older_rules()

    out = online_art.run()

    assert (out["error"], out["warning"], out["total"]) == (None, None, 0)
    assert _url(session, boss) is None
    assert covers.existing_cover(boss.id) is None
    assert session.get(Game, boss.id).online_art_checked_at > when
    assert _url(session, good) == f"{prefix}conebulus.jpg"
    assert _url(session, renewed) == f"{prefix}conewer.jpg"
    assert _url(session, gone) == f"{prefix}conogard.jpg"
    assert [_url(session, g) for g in (added, chosen, folder)] == [f"{prefix}cosoccer.jpg"] * 3
    assert _url(session, own) == "/api/games/1/cover"
    assert all(covers.existing_cover(g.id) for g in (good, renewed, gone, added, chosen, own, folder))
    assert igdb.saved == [(renewed.id, f"{prefix}conewer.jpg")]
    assert online_art.counts() == {"missing": 1, "screenshots": 0, "unchecked": 0}
    (report,) = (settings.data_dir / "reports").glob("box-art-*.csv")
    with report.open(encoding="utf-8-sig", newline="") as f:
        rows = [(r["Title"], r["Result"], r["IGDB name"]) for r in csv.DictReader(f)]
    assert rows == [("Boss", "cover removed", "Soccer Boss"), ("Uridium", "cover changed", "Uridium")]

    # Once only.
    igdb.asked.clear()
    online_art.run()
    assert igdb.asked == []


@pytest.mark.parametrize("trouble", ["nothing", "no match at all", "fields refused", "stopped"])
def test_an_odd_answer_never_takes_covers_away(igdb, session, trouble):
    when = datetime(2026, 12, 16, 15, 0)
    jax = _game(
        session, "Jax", "c64", online_art_checked_at=when, cover_url=f"{online_art.COVERS}coajax.jpg"
    )
    for i in range(online_art.LARGE):
        _game(session, f"Homebrew {i}", "c64", online_art_checked_at=when)
    _older_rules()
    if trouble != "nothing":
        igdb.add(C64, "Ajax", "Jax", image="coajax")
    if trouble in ("fields refused", "stopped"):
        igdb.add(C64, "Homebrew 1")
    if trouble == "fields refused":
        igdb.unknown = {"total_rating_count"}
    if trouble == "stopped":
        igdb.fail = [503] * 4
    online_art.run()
    assert _url(session, jax) == f"{online_art.COVERS}coajax.jpg"
    # And the next good answer still does it.
    igdb.unknown.clear()
    if trouble == "nothing":
        igdb.add(C64, "Ajax", "Jax", image="coajax")
    if trouble in ("nothing", "no match at all"):
        igdb.add(C64, "Homebrew 1")
    online_art.run()
    assert _url(session, jax) is None


def test_a_picture_that_didnt_download_is_tried_again(igdb, session, monkeypatch):
    for i in range(23):
        _game(session, f"Game {i}", "dos")
    igdb.add(DOS, "Game 3")
    good = covers.download_cover
    monkeypatch.setattr(covers, "download_cover", lambda game_id, url: None)

    out = online_art.run()
    assert out["found"] == 0
    assert out["warning"] == "1 of DOS's pictures didn't download; the next run tries them again."
    assert online_art.counts() == {"missing": 23, "screenshots": 0, "unchecked": 1}

    monkeypatch.setattr(covers, "download_cover", good)
    assert online_art.run()["found"] == 1


def test_art_that_arrived_meanwhile_stays(igdb, session, monkeypatch):
    g = _game(session, "Elite", "zx")
    igdb.add(ZX, "Elite")
    good = covers.download_cover

    def slow(game_id, url):
        session.get(Game, game_id).cover_url = "/api/games/1/cover"  # an upload, say
        session.commit()
        return good(game_id, url)

    monkeypatch.setattr(covers, "download_cover", slow)
    online_art.run()
    assert _url(session, g) == "/api/games/1/cover"


def test_a_field_igdb_dropped_doesnt_stop_it(igdb, session):
    g = _game(session, "Elite", "zx")
    igdb.add(ZX, "Elite")
    igdb.unknown.add("game_localizations.name")
    out = online_art.run()
    assert (out["found"], out["error"]) == (1, None)
    assert _url(session, g) is not None


def test_a_busy_igdb_is_asked_again(igdb, session):
    _game(session, "Elite", "zx")
    igdb.add(ZX, "Elite")
    igdb.fail = [429, 502]
    assert online_art.run()["found"] == 1
    _game(session, "Uridium", "zx")
    igdb.fail = [503] * 4
    out = online_art.run()
    assert out["error"] == "IGDB answered 503. Try again later."
    assert online_art.counts()["unchecked"] == 1


def test_a_refused_key_stops_with_a_plain_message(igdb, session):
    _game(session, "Elite", "zx")
    igdb.fail = [401]
    out = online_art.run()
    assert out["error"] == "IGDB didn't accept the key. Check the Client ID and Client secret."
    assert out["running"] is False
    assert online_art.counts()["unchecked"] == 1


def test_the_list_of_matches_is_saved(igdb, session):
    _game(session, "The Last Ninja", "c64")
    _game(session, "Arch Rivals", "c64")
    _game(session, "Uridium", "c64")
    _game(session, "Homebrew Thing", "c64")
    igdb.add(C64, "The Last Ninja")
    igdb.add(C64, "Arch Rivals: A Basketbrawl!")
    igdb.add(C64, "Uridium", image=None)
    online_art.run()
    (report,) = (settings.data_dir / "reports").glob("box-art-*.csv")
    with report.open(encoding="utf-8-sig", newline="") as f:
        rows = [(r["Title"], r["Result"], r["IGDB name"]) for r in csv.DictReader(f)]
    assert rows == [
        ("Arch Rivals", "similar name", "Arch Rivals: A Basketbrawl!"),
        ("Homebrew Thing", "not found", ""),
        ("The Last Ninja", "name", "The Last Ninja"),
        ("Uridium", "no cover on IGDB", "Uridium"),
    ]


def test_a_game_that_shows_a_screenshot_still_gets_its_cover(igdb, client, session):
    elite = _game(session, "Elite", "zx", screenshot_path="/media/zxspectrum/screenshots/Elite.png")
    other = _game(session, "Nobody Knows", "zx", screenshot_path="/media/zxspectrum/screenshots/Nobody.png")
    igdb.add(ZX, "Elite")
    out = online_art.run()
    assert (out["total"], out["found"]) == (2, 1)
    assert _url(session, elite) and session.get(Game, elite.id).has_screenshot is False
    assert session.get(Game, other.id).has_screenshot is True
    assert online_art.counts() == {"missing": 1, "screenshots": 1, "unchecked": 0}


def test_settings_button_starts_it_and_reports_progress(igdb, client, session, monkeypatch):
    _game(session, "Elite", "zx")
    igdb.add(ZX, "Elite")
    looked = []
    monkeypatch.setattr(online_art.local_media, "link_all_safely", lambda: looked.append(1))

    before = client.get("/api/metadata/box-art").json()
    assert before["ready"] is True
    assert (before["missing"], before["unchecked"]) == (1, 1)

    r = client.post("/api/metadata/box-art", json={})
    assert r.status_code == 202
    for _ in range(100):
        now = client.get("/api/metadata/box-art").json()
        if not now["running"]:
            break
        time.sleep(0.05)
    assert (now["found"], now["missing"], now["unchecked"], now["stage"]) == (1, 0, 0, None)
    assert looked  # the button looks in ES-DE's folder for new pictures first


def test_without_a_key_nothing_happens(client, session):
    _game(session, "Elite", "zx")
    assert client.get("/api/metadata/box-art").json()["ready"] is False
    r = client.post("/api/metadata/box-art", json={"retry": True})
    assert r.status_code == 400
    assert online_art.start() is False
    with pytest.raises(online_art.NotReady):
        online_art.run()
    assert online_art.status()["running"] is False


def test_the_secret_never_travels_in_an_address(monkeypatch):
    seen = []

    class Client:
        def __init__(self, **kw): ...
        def __enter__(self):
            return self

        def __exit__(self, *a): ...
        def post(self, url, **kw):
            seen.append((url, kw))
            return httpx.Response(
                200, json={"access_token": "t", "expires_in": 9}, request=httpx.Request("POST", url)
            )

    monkeypatch.setattr(igdb_api.httpx, "Client", Client)
    IGDBProvider("test-client", "test-secret")._mint_token()
    ((url, kw),) = seen
    assert "test-secret" not in url and "params" not in kw
    assert kw["data"]["client_secret"] == "test-secret"
