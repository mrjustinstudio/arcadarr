"""RetroCouch API (api/couch.py): systems, games, ROM download, covers,
profiles, saves and recently played."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import zipfile

import pytest
from sqlalchemy import select

from arcadarr.api import couch
from arcadarr.config import settings
from arcadarr.models import CouchPlay, CouchRomCache, CouchSave, Edition, Game, Platform

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def key(client, monkeypatch):
    """A named API key; every request sends it unless a test says not to."""
    monkeypatch.setenv("ARCADARR_DISABLE_RATE_LIMIT", "1")
    from arcadarr.services import api_keys

    plaintext = api_keys.create_key("couch-test")["key"]
    client.headers["X-Api-Key"] = plaintext
    return plaintext


def _platform(session, slug: str) -> Platform:
    return session.scalar(select(Platform).where(Platform.slug == slug))


def _game(session, slug: str, title: str, rel: str | None, data: bytes = b"ROM", **kw) -> Game:
    """A game with one edition whose file lives at ``<library>/<rel>``."""
    p = _platform(session, slug)
    g = Game(title=title, slug=title.lower().replace(" ", "-"), platform_id=p.id, **kw)
    session.add(g)
    session.flush()
    if rel is not None:
        path = settings.library_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        session.add(Edition(game_id=g.id, file_path=str(path), file_size=len(data)))
    session.commit()
    return g


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


# ---------- auth ----------


def test_every_endpoint_needs_a_key(client, session, monkeypatch):
    monkeypatch.setenv("ARCADARR_DISABLE_RATE_LIMIT", "1")
    g = _game(session, "nes", "Zelda", "nes/Zelda.nes")
    paths = [
        ("get", "/api/couch/systems"),
        ("get", "/api/couch/systems/nes/games"),
        ("get", f"/api/couch/games/{g.id}"),
        ("get", f"/api/couch/games/{g.id}/rom"),
        ("get", f"/api/couch/games/{g.id}/cover"),
        ("get", "/api/couch/profiles"),
        ("post", "/api/couch/profiles"),
        ("patch", "/api/couch/profiles/1"),
        ("delete", "/api/couch/profiles/1"),
        ("post", "/api/couch/profiles/1/unlock"),
        ("get", f"/api/couch/profiles/1/games/{g.id}/saves"),
        ("put", f"/api/couch/profiles/1/games/{g.id}/saves/sram/0"),
        ("get", f"/api/couch/profiles/1/games/{g.id}/saves/sram/0"),
        ("get", f"/api/couch/profiles/1/games/{g.id}/saves/sram/0/screenshot"),
        ("put", f"/api/couch/profiles/1/games/{g.id}/saves/sram/0/screenshot"),
        ("delete", f"/api/couch/profiles/1/games/{g.id}/saves/sram/0"),
        ("post", "/api/couch/profiles/1/played"),
        ("get", "/api/couch/profiles/1/recent"),
    ]
    # Sign-in is off (open mode), and still the couch API refuses.
    for method, path in paths:
        r = client.request(method, path)
        assert r.status_code == 401, (method, path, r.status_code)
    r = client.get("/api/couch/systems", headers={"X-Api-Key": "not-a-real-key-at-all"})
    assert r.status_code == 401


def test_key_and_session_both_work(client):
    from arcadarr.services import api_keys

    plaintext = api_keys.create_key("tv")["key"]
    assert client.get("/api/couch/systems", headers={"X-Api-Key": plaintext}).status_code == 200
    from arcadarr import security

    security.set_password("couch-test-pass")  # a session needs an account
    client.cookies.set(security.SESSION_COOKIE, security.issue_session_cookie())
    assert client.get("/api/couch/systems").status_code == 200


def test_revoked_key_refused(client):
    from arcadarr.services import api_keys

    made = api_keys.create_key("old-tv")
    api_keys.revoke(made["id"])
    assert client.get("/api/couch/systems", headers={"X-Api-Key": made["key"]}).status_code == 401


# ---------- systems and games ----------


def test_systems_only_supported_with_files(client, key, session):
    assert client.get("/api/couch/systems").json() == []
    _game(session, "snes", "Chrono Trigger", "snes/Chrono Trigger.sfc")
    _game(session, "snes", "Wanted Only", None)  # no file
    _game(session, "n64", "Mario 64", "n64/Mario 64.z64")  # unsupported system
    out = client.get("/api/couch/systems").json()
    snes = _platform(session, "snes")
    assert out == [{"slug": "snes", "name": snes.name, "short_name": "SNES", "game_count": 1}]
    _game(session, "nes", "Metroid", "nes/Metroid.zip", _zip({"Metroid.nes": b"x"}))
    assert [s["slug"] for s in client.get("/api/couch/systems").json()] == ["nes", "snes"]


def test_systems_constant():
    assert couch.COUCH_SYSTEMS == ("nes", "snes", "md", "sms", "gg", "gb", "gbc", "gba", "pcengine", "a2600")


def test_top_games_lists_cover_every_system():
    assert set(couch.TOP_GAMES) == set(couch.COUCH_SYSTEMS)
    for slug, titles in couch.TOP_GAMES.items():
        assert len(titles) == 10, slug
        assert len({t.lower() for t in titles}) == 10, slug


def test_new_systems_listed_with_their_extensions(client, key, session):
    _game(session, "md", "Gunstar Heroes", "md/Gunstar Heroes.md")
    _game(session, "md", "Comix Zone", "md/Comix Zone.bin")
    _game(session, "md", "Ecco", "md/Ecco.gen")
    _game(session, "sms", "Psycho Fox", "sms/Psycho Fox.sms")
    _game(session, "gg", "Ristar", "gg/Ristar.gg")
    _game(session, "gb", "Tetris", "gb/Tetris.zip", _zip({"Tetris.gb": b"x"}))
    _game(session, "gbc", "Shantae", "gbc/Shantae.gbc")
    _game(session, "gba", "Golden Sun", "gba/Golden Sun.gba")
    _game(session, "pcengine", "Air Zonk", "pcengine/Air Zonk.pce")
    _game(session, "a2600", "Adventure", "a2600/Adventure.a26")
    _game(session, "a2600", "Combat", "a2600/Combat.bin")
    out = {s["slug"]: s["game_count"] for s in client.get("/api/couch/systems").json()}
    assert list(out) == ["md", "sms", "gg", "gb", "gbc", "gba", "pcengine", "a2600"]
    assert out["md"] == 3 and out["a2600"] == 2
    r = client.get("/api/couch/systems/gba/top").json()
    assert [i["title"] for i in r["items"]] == ["Golden Sun"]
    tetris = client.get("/api/couch/systems/gb/games").json()["items"][0]
    rom = client.get(f"/api/couch/games/{tetris['id']}/rom")
    assert rom.status_code == 200 and rom.content == b"x"


def test_games_list_sort_search_page(client, key, session):
    _game(session, "nes", "zelda", "nes/zelda.nes")
    _game(session, "nes", "Castlevania", "nes/Castlevania.nes", cover_url="http://x/c.jpg")
    _game(session, "nes", "Batman", "nes/Batman.unf")
    _game(session, "nes", "No File", None)
    _game(session, "nes", "Text File", "nes/readme.txt")  # not a ROM extension
    r = client.get("/api/couch/systems/nes/games").json()
    assert r["total"] == 3
    assert [i["title"] for i in r["items"]] == ["Batman", "Castlevania", "zelda"]
    cv = r["items"][1]
    assert cv["cover"] == f"/api/couch/games/{cv['id']}/cover"
    assert r["items"][0]["cover"] is None
    assert r["items"][0]["size"] == 3
    assert set(cv) == {"id", "title", "year", "cover", "size"}

    r = client.get("/api/couch/systems/nes/games", params={"q": "CASTLE"}).json()
    assert r["total"] == 1 and r["items"][0]["title"] == "Castlevania"
    r = client.get("/api/couch/systems/nes/games", params={"q": "%"}).json()
    assert r["total"] == 0

    r = client.get("/api/couch/systems/nes/games", params={"page": 2, "size": 2}).json()
    assert r["total"] == 3 and [i["title"] for i in r["items"]] == ["zelda"]


def test_games_list_unsupported_system_404(client, key):
    assert client.get("/api/couch/systems/n64/games").status_code == 404
    assert client.get("/api/couch/systems/nope/games").status_code == 404


def test_game_detail(client, key, session):
    from datetime import date

    g = _game(
        session,
        "snes",
        "Chrono Trigger",
        "snes/Chrono Trigger (USA).sfc",
        b"chrono",
        description="Time travel",
        developer="Square",
        publisher="Square",
        genres=["RPG"],
        release_date=date(1995, 3, 11),
    )
    d = client.get(f"/api/couch/games/{g.id}").json()
    assert d == {
        "id": g.id,
        "title": "Chrono Trigger",
        "year": 1995,
        "system": "snes",
        "description": "Time travel",
        "developer": "Square",
        "publisher": "Square",
        "genres": ["RPG"],
        "players": None,
        "cover": None,
        "file": {"name": "Chrono Trigger (USA).sfc", "size": 6, "sha1": hashlib.sha1(b"chrono").hexdigest()},
    }


def test_game_detail_404s(client, key, session):
    assert client.get("/api/couch/games/9999").status_code == 404
    nofile = _game(session, "nes", "No File", None)
    assert client.get(f"/api/couch/games/{nofile.id}").status_code == 404
    other = _game(session, "n64", "Mario 64", "n64/Mario 64.z64")
    assert client.get(f"/api/couch/games/{other.id}").status_code == 404
    assert client.get(f"/api/couch/games/{other.id}/rom").status_code == 404


# ---------- ROM download ----------


def test_rom_plain_file(client, key, session):
    g = _game(session, "nes", "Zelda", "nes/Zelda.nes", b"NES\x1a" + b"z" * 100)
    r = client.get(f"/api/couch/games/{g.id}/rom")
    assert r.status_code == 200
    assert r.content == b"NES\x1a" + b"z" * 100
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["content-length"] == "104"
    sha = hashlib.sha1(r.content).hexdigest()
    assert r.headers["etag"] == f'"{sha}"'
    detail = client.get(f"/api/couch/games/{g.id}").json()["file"]
    assert detail == {"name": "Zelda.nes", "size": 104, "sha1": sha}
    # Unchanged: 304.
    r2 = client.get(f"/api/couch/games/{g.id}/rom", headers={"If-None-Match": f'"{sha}"'})
    assert r2.status_code == 304


def test_rom_zip_sends_first_valid_member(client, key, session):
    rom = b"SNESROM" * 50
    data = _zip({"readme.txt": b"hello", "sub/": b"", "Game (USA).smc": rom, "Other.sfc": b"other"})
    g = _game(session, "snes", "Game", "snes/Game (USA).zip", data)
    d = client.get(f"/api/couch/games/{g.id}").json()["file"]
    assert d == {"name": "Game (USA).smc", "size": len(rom), "sha1": hashlib.sha1(rom).hexdigest()}
    r = client.get(f"/api/couch/games/{g.id}/rom")
    assert r.status_code == 200
    assert r.content == rom
    assert r.headers["content-length"] == str(len(rom))
    assert r.headers["etag"] == f'"{hashlib.sha1(rom).hexdigest()}"'
    # The list shows the ROM's size once it is known, not the zip's.
    item = client.get("/api/couch/systems/snes/games").json()["items"][0]
    assert item["size"] == len(rom)


def test_rom_zip_without_rom_is_422(client, key, session):
    g = _game(session, "nes", "Bad", "nes/Bad.zip", _zip({"readme.txt": b"x"}))
    assert client.get(f"/api/couch/games/{g.id}/rom").status_code == 422
    broken = _game(session, "nes", "Broken", "nes/Broken.zip", b"not a zip")
    assert client.get(f"/api/couch/games/{broken.id}/rom").status_code == 422


@pytest.mark.skipif(importlib.util.find_spec("py7zr") is None, reason="py7zr not installed")
def test_rom_7z(client, key, session, tmp_path):  # pragma: no cover - optional dependency
    import py7zr

    src = tmp_path / "Game.sfc"
    src.write_bytes(b"seven" * 10)
    dest = settings.library_dir / "snes" / "Game.7z"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with py7zr.SevenZipFile(dest, "w") as sz:
        sz.write(src, "Game.sfc")
    p = _platform(session, "snes")
    g = Game(title="Game", slug="game", platform_id=p.id)
    session.add(g)
    session.flush()
    session.add(Edition(game_id=g.id, file_path=str(dest), file_size=dest.stat().st_size))
    session.commit()
    assert client.get(f"/api/couch/games/{g.id}/rom").content == b"seven" * 10


def test_rom_hash_is_cached(client, key, session, monkeypatch):
    g = _game(session, "nes", "Zelda", "nes/Zelda.nes", b"abc")
    client.get(f"/api/couch/games/{g.id}")
    calls = []
    real = couch._hash_file
    monkeypatch.setattr(couch, "_hash_file", lambda p: calls.append(p) or real(p))
    client.get(f"/api/couch/games/{g.id}")
    client.get(f"/api/couch/games/{g.id}/rom")
    assert calls == []
    session.expire_all()
    assert session.scalar(select(CouchRomCache)).sha1 == hashlib.sha1(b"abc").hexdigest()
    # The file changes: hashed again.
    import os

    path = settings.library_dir / "nes" / "Zelda.nes"
    path.write_bytes(b"abcd")
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    d = client.get(f"/api/couch/games/{g.id}").json()["file"]
    assert d["sha1"] == hashlib.sha1(b"abcd").hexdigest() and d["size"] == 4
    assert len(calls) == 1


def test_rom_path_outside_library_refused(client, key, session, tmp_path):
    secret = tmp_path / "outside" / "secret.nes"
    secret.parent.mkdir()
    secret.write_bytes(b"secret")
    p = _platform(session, "nes")
    g = Game(title="Escape", slug="escape", platform_id=p.id)
    session.add(g)
    session.flush()
    session.add(Edition(game_id=g.id, file_path=str(secret), file_size=6))
    # A path that starts in the library and climbs out of it.
    g2 = Game(title="Climb", slug="climb", platform_id=p.id)
    session.add(g2)
    session.flush()
    climb = str(settings.library_dir / "nes" / ".." / ".." / "outside" / "secret.nes")
    session.add(Edition(game_id=g2.id, file_path=climb, file_size=6))
    session.commit()
    for gid in (g.id, g2.id):
        assert client.get(f"/api/couch/games/{gid}/rom").status_code == 403
        assert client.get(f"/api/couch/games/{gid}").status_code == 403


def test_rom_missing_file_404(client, key, session):
    g = _game(session, "nes", "Gone", "nes/Gone.nes")
    (settings.library_dir / "nes" / "Gone.nes").unlink()
    assert client.get(f"/api/couch/games/{g.id}/rom").status_code == 404


# ---------- covers ----------


def test_cover_reuses_game_cover(client, key, session):
    from arcadarr.services import covers

    g = _game(session, "nes", "Zelda", "nes/Zelda.nes")
    assert client.get(f"/api/couch/games/{g.id}/cover").status_code == 404
    covers.covers_dir().mkdir(parents=True, exist_ok=True)
    (covers.covers_dir() / f"{g.id}.png").write_bytes(PNG)
    r = client.get(f"/api/couch/games/{g.id}/cover")
    assert r.status_code == 200 and r.content == PNG


def test_cover_exempt_from_rate_limit():
    from arcadarr.middleware import _EXEMPT_GET

    assert _EXEMPT_GET.match("/api/couch/games/12/cover")
    assert _EXEMPT_GET.match("/api/games/12/cover")
    assert not _EXEMPT_GET.match("/api/couch/games/12/rom")


def test_cover_not_rate_limited_live(client, session, monkeypatch):
    from arcadarr.services import api_keys

    monkeypatch.delenv("ARCADARR_DISABLE_RATE_LIMIT", raising=False)
    plaintext = api_keys.create_key("tv-covers")["key"]
    g = _game(session, "nes", "Zelda", "nes/Zelda.nes")
    codes = {
        client.get(f"/api/couch/games/{g.id}/cover", headers={"X-Api-Key": plaintext}).status_code
        for _ in range(70)
    }
    assert codes == {404}


# ---------- profiles ----------


def test_profiles_crud(client, key):
    r = client.post("/api/couch/profiles", json={"name": "Alex", "color": "#3366FF", "avatar": "mario"})
    assert r.status_code == 201
    p = r.json()
    assert p["name"] == "Alex" and p["color"] == "#3366ff" and p["has_pin"] is False
    assert "pin_hash" not in p and "pin" not in p
    assert client.post("/api/couch/profiles", json={"name": "alex", "color": "#000"}).status_code == 409
    assert client.post("/api/couch/profiles", json={"name": "X", "color": "blue"}).status_code == 422
    assert client.post("/api/couch/profiles", json={"name": "   "}).status_code == 422

    kid = client.post("/api/couch/profiles", json={"name": "Kid", "color": "#f00", "pin": "1234"}).json()
    assert kid["has_pin"] is True
    names = [x["name"] for x in client.get("/api/couch/profiles").json()]
    assert names == ["Alex", "Kid"]
    assert all("pin_hash" not in x for x in client.get("/api/couch/profiles").json())

    r = client.patch(f"/api/couch/profiles/{p['id']}", json={"name": "ALEX", "avatar": ""})
    assert r.status_code == 200 and r.json()["name"] == "ALEX" and r.json()["avatar"] == ""
    assert client.patch(f"/api/couch/profiles/{p['id']}", json={"name": "kid"}).status_code == 409
    assert client.patch("/api/couch/profiles/999", json={"name": "x"}).status_code == 404

    assert client.delete(f"/api/couch/profiles/{p['id']}").status_code == 204
    assert client.delete(f"/api/couch/profiles/{p['id']}").status_code == 404
    assert [x["name"] for x in client.get("/api/couch/profiles").json()] == ["Kid"]


def test_profile_pin(client, key, session):
    from arcadarr.models import CouchProfile

    p = client.post("/api/couch/profiles", json={"name": "Kid", "color": "#123456", "pin": "4321"}).json()
    stored = session.get(CouchProfile, p["id"]).pin_hash
    assert stored and "4321" not in stored and stored.startswith("pbkdf2_sha256$")
    url = f"/api/couch/profiles/{p['id']}/unlock"
    assert client.post(url, json={"pin": "4321"}).status_code == 200
    assert client.post(url, json={"pin": "0000"}).status_code == 403
    assert client.post(url, json={}).status_code == 403
    # Change, then remove.
    assert client.patch(f"/api/couch/profiles/{p['id']}", json={"pin": "1111"}).json()["has_pin"] is True
    assert client.post(url, json={"pin": "4321"}).status_code == 403
    assert client.post(url, json={"pin": "1111"}).status_code == 200
    # A PATCH that doesn't mention the PIN keeps it.
    assert client.patch(f"/api/couch/profiles/{p['id']}", json={"color": "#000000"}).json()["has_pin"] is True
    assert client.patch(f"/api/couch/profiles/{p['id']}", json={"pin": None}).json()["has_pin"] is False
    assert client.post(url, json={"pin": "anything"}).status_code == 200
    assert client.post("/api/couch/profiles/999/unlock", json={"pin": "1"}).status_code == 404


# ---------- saves ----------


@pytest.fixture
def owner(client, key, session):
    g = _game(session, "snes", "Chrono Trigger", "snes/Chrono Trigger.sfc")
    p = client.post("/api/couch/profiles", json={"name": "P1", "color": "#ffffff"}).json()
    return p["id"], g.id


def test_save_round_trip(client, owner):
    pid, gid = owner
    base = f"/api/couch/profiles/{pid}/games/{gid}/saves"
    assert client.get(base).json() == []
    data = b"\x01\x02" * 4096
    r = client.put(f"{base}/sram/0", content=data)
    assert r.status_code == 200
    meta = r.json()
    assert meta["kind"] == "sram" and meta["slot"] == 0 and meta["size"] == len(data)
    assert meta["sha1"] == hashlib.sha1(data).hexdigest() and meta["screenshot"] is None
    assert meta["updated_at"].endswith("Z")
    g = client.get(f"{base}/sram/0")
    assert g.status_code == 200 and g.content == data
    assert g.headers["etag"] == f'"{meta["sha1"]}"'
    assert client.get(f"{base}/sram/0/screenshot").status_code == 404

    # Overwrite in place; no stray temp files left behind.
    client.put(f"{base}/sram/0", content=b"new")
    assert client.get(f"{base}/sram/0").content == b"new"
    files = sorted(p.name for p in (settings.data_dir / "couch" / "saves" / str(pid) / str(gid)).iterdir())
    assert files == ["sram-0.bin"]
    assert len(client.get(base).json()) == 1

    assert client.delete(f"{base}/sram/0").status_code == 204
    assert client.get(f"{base}/sram/0").status_code == 404
    assert client.delete(f"{base}/sram/0").status_code == 404
    assert client.get(base).json() == []


def test_state_slots_and_screenshot(client, owner):
    pid, gid = owner
    base = f"/api/couch/profiles/{pid}/games/{gid}/saves"
    shot = base64.b64encode(PNG).decode()
    r = client.put(f"{base}/state/99", content=b"auto", headers={"X-Screenshot": shot})
    assert r.status_code == 200
    assert r.json()["screenshot"] == f"{base}/state/99/screenshot"
    s = client.get(f"{base}/state/99/screenshot")
    assert s.status_code == 200 and s.content == PNG and s.headers["content-type"] == "image/png"
    for slot in (0, 1, 2, 3):
        assert client.put(f"{base}/state/{slot}", content=b"s").status_code == 200
    assert [(m["kind"], m["slot"]) for m in client.get(base).json()] == [
        ("state", 0),
        ("state", 1),
        ("state", 2),
        ("state", 3),
        ("state", 99),
    ]
    # Slot rules.
    assert client.put(f"{base}/state/4", content=b"s").status_code == 422
    assert client.put(f"{base}/sram/1", content=b"s").status_code == 422
    assert client.put(f"{base}/movie/0", content=b"s").status_code == 422
    # Rewriting a state without a picture drops the old picture.
    client.put(f"{base}/state/99", content=b"auto2")
    assert client.get(f"{base}/state/99/screenshot").status_code == 404
    # The picture can also be sent as its own body.
    r = client.put(f"{base}/state/99/screenshot", content=PNG)
    assert r.status_code == 200 and r.json()["has_screenshot"] is True
    assert client.get(f"{base}/state/99/screenshot").content == PNG
    assert client.put(f"{base}/state/2/screenshot", content=b"not png").status_code == 400
    assert client.put(f"{base}/sram/0/screenshot", content=PNG).status_code == 404  # no such save


def test_save_screenshot_checks(client, owner):
    pid, gid = owner
    url = f"/api/couch/profiles/{pid}/games/{gid}/saves/state/0"
    assert client.put(url, content=b"s", headers={"X-Screenshot": "!!!notbase64"}).status_code == 400
    not_png = base64.b64encode(b"GIF89a....").decode()
    assert client.put(url, content=b"s", headers={"X-Screenshot": not_png}).status_code == 400
    big = base64.b64encode(PNG + b"\x00" * (512 * 1024)).decode()
    assert client.put(url, content=b"s", headers={"X-Screenshot": big}).status_code == 413
    assert client.get(url).status_code == 404  # nothing was written


def test_save_size_cap(client, owner):
    pid, gid = owner
    url = f"/api/couch/profiles/{pid}/games/{gid}/saves/state/1"
    assert client.put(url, content=b"x" * (16 * 1024 * 1024)).status_code == 200
    r = client.put(url, content=b"y" * (16 * 1024 * 1024 + 1))
    assert r.status_code == 413
    # The old save is untouched.
    assert client.get(url).content[:1] == b"x"
    assert client.put(url, content=b"").status_code == 400


def test_save_size_cap_without_content_length(client, owner):
    pid, gid = owner
    url = f"/api/couch/profiles/{pid}/games/{gid}/saves/state/2"

    def chunks():
        for _ in range(17):
            yield b"z" * (1024 * 1024)

    assert client.put(url, content=chunks()).status_code == 413
    assert client.get(url).status_code == 404


def test_a_save_over_a_megabyte_is_kept(client, owner):
    """A save state is often a few MB; the app's 1 MB limit for other
    requests doesn't apply to it (main.MAX_BODY)."""
    pid, gid = owner
    url = f"/api/couch/profiles/{pid}/games/{gid}/saves/state/3"
    big = b"s" * (4 * 1024 * 1024)
    assert client.put(url, content=big).status_code in (200, 201)
    assert client.get(url).content == big


def test_saves_need_real_profile_and_game(client, owner):
    pid, gid = owner
    assert client.put(f"/api/couch/profiles/999/games/{gid}/saves/sram/0", content=b"s").status_code == 404
    assert client.put(f"/api/couch/profiles/{pid}/games/999/saves/sram/0", content=b"s").status_code == 404
    assert client.get(f"/api/couch/profiles/999/games/{gid}/saves").status_code == 404


def test_deleting_profile_deletes_its_saves(client, owner, session):
    pid, gid = owner
    other = client.post("/api/couch/profiles", json={"name": "P2", "color": "#000000"}).json()["id"]
    shot = base64.b64encode(PNG).decode()
    client.put(f"/api/couch/profiles/{pid}/games/{gid}/saves/sram/0", content=b"mine")
    state_url = f"/api/couch/profiles/{pid}/games/{gid}/saves/state/1"
    client.put(state_url, content=b"st", headers={"X-Screenshot": shot})
    client.put(f"/api/couch/profiles/{other}/games/{gid}/saves/sram/0", content=b"theirs")
    client.post(f"/api/couch/profiles/{pid}/played", json={"game_id": gid, "seconds": 5})
    folder = settings.data_dir / "couch" / "saves" / str(pid)
    assert folder.is_dir()

    assert client.delete(f"/api/couch/profiles/{pid}").status_code == 204
    assert not folder.exists()
    session.expire_all()
    assert session.scalars(select(CouchSave).where(CouchSave.profile_id == pid)).all() == []
    assert session.scalars(select(CouchPlay).where(CouchPlay.profile_id == pid)).all() == []
    # The other profile's save is untouched.
    assert client.get(f"/api/couch/profiles/{other}/games/{gid}/saves/sram/0").content == b"theirs"


# ---------- recently played ----------


def test_played_and_recent(client, key, session):
    a = _game(session, "nes", "Alpha", "nes/Alpha.nes")
    b = _game(session, "snes", "Bravo", "snes/Bravo.sfc")
    c = _game(session, "nes", "Charlie", "nes/Charlie.nes")
    pid = client.post("/api/couch/profiles", json={"name": "P", "color": "#abcdef"}).json()["id"]
    other = client.post("/api/couch/profiles", json={"name": "Q", "color": "#abcdef"}).json()["id"]
    url = f"/api/couch/profiles/{pid}/played"
    r = client.post(url, json={"game_id": a.id, "seconds": 60})
    assert r.status_code == 200 and r.json()["play_count"] == 1 and r.json()["seconds_played"] == 60
    client.post(url, json={"game_id": b.id, "seconds": 10})
    client.post(url, json={"game_id": c.id, "seconds": 10})
    r = client.post(url, json={"game_id": a.id, "seconds": 30})
    assert r.json()["play_count"] == 2 and r.json()["seconds_played"] == 90
    client.post(f"/api/couch/profiles/{other}/played", json={"game_id": b.id})

    rec = client.get(f"/api/couch/profiles/{pid}/recent").json()
    assert [i["title"] for i in rec["items"]] == ["Alpha", "Charlie", "Bravo"]
    first = rec["items"][0]
    assert {"id", "title", "year", "cover", "size"} <= set(first)
    assert first["play_count"] == 2 and first["seconds_played"] == 90
    assert [i["title"] for i in client.get(f"/api/couch/profiles/{pid}/recent?limit=2").json()["items"]] == [
        "Alpha",
        "Charlie",
    ]
    assert first["system"] == "nes"
    nes = client.get(f"/api/couch/profiles/{pid}/recent?system=nes").json()["items"]
    assert [i["title"] for i in nes] == ["Alpha", "Charlie"]
    snes = client.get(f"/api/couch/profiles/{pid}/recent?system=snes").json()["items"]
    assert [i["title"] for i in snes] == ["Bravo"]
    assert client.get(f"/api/couch/profiles/{pid}/recent?system=n64").json()["items"] == []
    theirs = client.get(f"/api/couch/profiles/{other}/recent").json()["items"]
    assert [i["title"] for i in theirs] == ["Bravo"]

    assert client.post(url, json={"game_id": 9999, "seconds": 1}).status_code == 404
    assert client.post(url, json={"game_id": a.id, "seconds": -1}).status_code == 422
    assert client.post("/api/couch/profiles/999/played", json={"game_id": a.id}).status_code == 404
    assert client.get("/api/couch/profiles/999/recent").status_code == 404


def test_new_tables_created_on_existing_install(tmp_path):
    """An install from before RetroCouch gets the couch tables at start-up."""
    from sqlalchemy import inspect

    from arcadarr import db as db_module
    from arcadarr.models import Base

    db_module.reset_engine()
    engine = db_module.get_engine()
    for name in ("couch_rom_cache", "couch_save", "couch_play", "couch_profile"):
        Base.metadata.tables[name].drop(engine, checkfirst=True)
    assert "couch_profile" not in inspect(engine).get_table_names()
    db_module.init_db()
    names = set(inspect(engine).get_table_names())
    assert {"couch_profile", "couch_save", "couch_play", "couch_rom_cache"} <= names


def test_top_games_in_list_order_skipping_missing(client, key, session):
    _game(session, "nes", "Metroid", "nes/Metroid.nes")
    _game(session, "nes", "Super Mario Bros. 3", "nes/smb3.nes")
    _game(session, "nes", "Contra", None)  # no file: skipped
    _game(session, "nes", "Batman", "nes/Batman.nes")  # not on the list
    r = client.get("/api/couch/systems/nes/top").json()
    assert [i["title"] for i in r["items"]] == ["Super Mario Bros. 3", "Metroid"]
    assert set(r["items"][0]) == {"id", "title", "year", "cover", "size"}
    assert client.get("/api/couch/systems/snes/top").json() == {"items": []}
    assert client.get("/api/couch/systems/n64/top").status_code == 404
