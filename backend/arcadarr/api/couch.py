"""RetroCouch API: what the Apple TV player app talks to.

The TV app lists the library's games for the systems it can play
(``COUCH_SYSTEMS``), downloads one ROM at a time to play on the box, and
keeps each player's saves here on the server. Endpoints live under
``/api/couch`` and always need a signed-in session or a key sent as
``X-Api-Key`` (a TV linked with a code, see ``couch_link.py``, or a named
key from Settings > Security), even when the rest of Arcadarr is left open:
they hand out ROMs and write files.

ROM files are read where the library scan or the import pipeline recorded
them (``Edition.file_path``, an absolute path) and must resolve inside the
library folder (``ARCADARR_LIBRARY_DIR``). A zipped ROM is unpacked on the
fly and only the ROM inside is sent. Saves are written under
``<data dir>/couch/saves/<profile id>/<game id>/``.

See ``docs/couch-api.md`` for the contract.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import importlib.util
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session, selectinload

from .. import security, url_base
from ..config import settings
from ..db import SessionLocal
from ..models import (
    CouchPlay,
    CouchProfile,
    CouchRomCache,
    CouchSave,
    Edition,
    Game,
    Platform,
    _utcnow,
)
from ..organize import archives
from ..services import couch_devices, library_folders
from ..words import tr
from . import games as games_api

# Systems the TV app can play, by Arcadarr platform slug, in the order the
# app lists them. Adding one is one entry here (and a core in the TV app).
COUCH_SYSTEMS: tuple[str, ...] = (
    "nes",
    "snes",
    "md",
    "sms",
    "gg",
    "gb",
    "gbc",
    "gba",
    "pcengine",
    "a2600",
)

MAX_SAVE_BYTES = 16 * 1024 * 1024
MAX_SCREENSHOT_BYTES = 512 * 1024
# Largest ROM taken out of an archive (read into memory to send it).
MAX_ARCHIVE_ROM_BYTES = 64 * 1024 * 1024
SAVE_KINDS = ("sram", "state")
STATE_SLOTS = (0, 1, 2, 3, 99)  # 99 = auto
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def require_auth(request: Request) -> None:
    """A session cookie, an API key or a linked TV's key (see
    ``couch_link.py``), whether or not sign-in is turned on."""
    cookie = request.cookies.get(security.SESSION_COOKIE)
    api_key = request.headers.get("x-api-key") or request.query_params.get("api_key")
    if (
        security.authenticate_request(cookie=cookie, api_key=api_key) is None
        and couch_devices.device_for(request) is None
    ):
        raise HTTPException(
            status_code=401,
            detail=tr("Authentication required"),
            headers={"WWW-Authenticate": "X-Api-Key"},
        )


router = APIRouter(prefix="/api/couch", tags=["couch"], dependencies=[Depends(require_auth)])


def _session():
    with SessionLocal() as s:
        yield s


def _iso(dt: datetime | None) -> str | None:
    return None if dt is None else dt.isoformat() + "Z"


# ---------- which files are playable ----------


def _archive_exts() -> set[str]:
    exts = {".zip"}
    if importlib.util.find_spec("py7zr") is not None:
        exts.add(".7z")
    return exts


def _rom_exts(platform: Platform) -> set[str]:
    return {e.lower() for e in (platform.rom_extensions or [])}


def _playable_exts(platform: Platform) -> set[str]:
    return _rom_exts(platform) | _archive_exts()


def _playable_clause(platform: Platform):
    """SQL: the edition's file has an extension the TV app can use."""
    path = func.lower(Edition.file_path)
    return or_(*[path.like(f"%{ext}") for ext in sorted(_playable_exts(platform))])


def _has_file(platform: Platform):
    return exists().where(and_(Edition.game_id == Game.id, _playable_clause(platform)))


def _pick_edition(game: Game, platform: Platform) -> Edition | None:
    """The edition the TV app gets: best quality first, a bare ROM before
    an archive, then the oldest."""
    exts = _playable_exts(platform)
    roms = _rom_exts(platform)
    cands = [e for e in game.editions if Path(e.file_path).suffix.lower() in exts]
    if not cands:
        return None
    cands.sort(
        key=lambda e: (-(e.quality_score or 0), 0 if Path(e.file_path).suffix.lower() in roms else 1, e.id)
    )
    return cands[0]


def _couch_platform(s: Session, slug: str) -> Platform:
    if slug not in COUCH_SYSTEMS:
        raise HTTPException(
            status_code=404, detail=tr("System {slug} is not available on RetroCouch", slug=repr(slug))
        )
    p = s.scalar(select(Platform).where(Platform.slug == slug))
    if p is None:
        raise HTTPException(status_code=404, detail=tr("System {slug} not found", slug=repr(slug)))
    return p


def _couch_game(s: Session, game_id: int) -> tuple[Game, Platform, Edition]:
    g = s.scalar(select(Game).where(Game.id == game_id).options(selectinload(Game.editions)))
    if g is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    p = s.get(Platform, g.platform_id)
    if p is None or p.slug not in COUCH_SYSTEMS:
        raise HTTPException(status_code=404, detail=tr("This game's system is not available on RetroCouch"))
    ed = _pick_edition(g, p)
    if ed is None:
        raise HTTPException(status_code=404, detail=tr("This game has no playable file"))
    return g, p, ed


# ---------- ROM files ----------


@dataclass
class RomInfo:
    path: Path
    member: str | None  # name inside the archive, None for a bare ROM
    name: str
    size: int
    sha1: str


def _source_path(edition: Edition) -> Path:
    """The edition's file, refused unless it sits inside one of the library
    folders (a file there that is a link to elsewhere counts: people link ROM
    folders in). The file itself is tried first, so a sleeping drive gets
    its chance to wake; only when it can't be opened and its folder is
    offline (or still being checked) is the answer 503, never 404: the game
    isn't gone, its drive is just off."""
    if settings.library_dir is None:
        raise HTTPException(
            status_code=503, detail=tr("No library folder is configured (ARCADARR_LIBRARY_DIR).")
        )
    s = object_session(edition)
    folders = library_folders.all_folders(s) if s is not None else []
    roots = [Path(os.path.abspath(r)) for r in (library_folders.path_of(f) for f in folders) if r is not None]
    if not roots:
        roots = [Path(os.path.abspath(settings.library_dir))]
    p = Path(edition.file_path)
    if not p.is_absolute():
        p = Path(settings.library_dir) / p
    p = Path(os.path.abspath(p))  # ".." taken out; links not followed
    if not any(p.is_relative_to(root) for root in roots):
        raise HTTPException(status_code=403, detail=tr("This game's file is outside the library folder"))
    try:
        if p.is_file():
            return p
    except OSError:
        pass
    folder = library_folders.folder_of(p, folders)
    if folder is not None and library_folders.offline_reason(folder, s) is not None:
        raise HTTPException(
            status_code=503, detail=tr("This game's library folder can't be reached right now")
        )
    raise HTTPException(status_code=404, detail=tr("This game's file is missing on disk"))


def _read_archive_rom(path: Path, rom_exts: set[str]) -> tuple[str, bytes]:
    """The first file in the archive with one of the system's ROM extensions."""
    suffix = path.suffix.lower()
    if suffix == ".zip":
        try:
            with zipfile.ZipFile(path) as zf:
                for info in zf.infolist():
                    if info.is_dir() or PurePosixPath(info.filename).suffix.lower() not in rom_exts:
                        continue
                    if info.file_size > MAX_ARCHIVE_ROM_BYTES:
                        raise HTTPException(status_code=413, detail=tr("The ROM in this archive is too big"))
                    return PurePosixPath(info.filename).name, zf.read(info)
        except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, OSError) as e:
            raise HTTPException(status_code=422, detail=tr("Can't read this zip: {e}", e=e)) from e
    elif suffix == ".7z":
        with tempfile.TemporaryDirectory(prefix="couch-7z-") as td:
            res = archives.extract(path, Path(td))
            if not res.ok:
                raise HTTPException(status_code=422, detail=res.error or tr("Can't read this 7z"))
            for f in sorted(res.files, key=lambda x: x.relative_to(td).as_posix()):
                if f.suffix.lower() in rom_exts:
                    if f.stat().st_size > MAX_ARCHIVE_ROM_BYTES:
                        raise HTTPException(status_code=413, detail=tr("The ROM in this archive is too big"))
                    return f.name, f.read_bytes()
    raise HTTPException(status_code=422, detail=tr("No ROM for this system inside the archive"))


def _hash_file(path: Path) -> str:
    # (No-Intro/Redump dats name ROMs by SHA-1; this matches them, it protects nothing)
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    h = hashlib.sha1(usedforsecurity=False)
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _store_cache(s: Session, edition: Edition, path: Path, st: os.stat_result, info: RomInfo) -> None:
    row = s.get(CouchRomCache, edition.id)
    if row is None:
        row = CouchRomCache(edition_id=edition.id)
        s.add(row)
    row.src_path = str(path)
    row.src_size = st.st_size
    row.src_mtime_ns = st.st_mtime_ns
    row.member = info.member
    row.name = info.name
    row.size = info.size
    row.sha1 = info.sha1
    row.computed_at = _utcnow()
    try:
        s.commit()
    except IntegrityError:  # another request cached it first
        s.rollback()


def _rom_info(s: Session, edition: Edition, platform: Platform, *, want_bytes: bool = False):
    """``(RomInfo, bytes or None)``. Size and SHA-1 describe exactly what
    ``/rom`` sends, and are cached until the file changes. Bytes are only
    returned for an archive when ``want_bytes`` is set."""
    path = _source_path(edition)
    st = path.stat()
    is_archive = path.suffix.lower() in _archive_exts()
    row = s.get(CouchRomCache, edition.id)
    fresh = (
        row is not None
        and row.src_path == str(path)
        and row.src_size == st.st_size
        and row.src_mtime_ns == st.st_mtime_ns
    )
    if fresh and not (is_archive and want_bytes):
        return RomInfo(path, row.member, row.name, row.size, row.sha1), None
    if is_archive:
        name, data = _read_archive_rom(path, _rom_exts(platform))
        # (the dats' SHA-1 of the ROM inside an archive, to match them; not for security)
        # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
        info = RomInfo(path, name, name, len(data), hashlib.sha1(data, usedforsecurity=False).hexdigest())
    else:
        data = None
        info = RomInfo(path, None, path.name, st.st_size, _hash_file(path))
    if not fresh or row.sha1 != info.sha1 or row.size != info.size:
        _store_cache(s, edition, path, st, info)
    return info, data


# ---------- shapes ----------


def _year(g: Game) -> int | None:
    return g.release_date.year if g.release_date else None


def _cover(g: Game) -> str | None:
    return url_base.prefix(f"/api/couch/games/{g.id}/cover") if g.has_cover else None


def _item(s: Session, g: Game, p: Platform) -> dict:
    ed = _pick_edition(g, p)
    size = None
    if ed is not None:
        cached = s.get(CouchRomCache, ed.id)
        size = cached.size if cached is not None else ed.file_size
    return {"id": g.id, "title": g.title, "year": _year(g), "cover": _cover(g), "size": size}


# ---------- systems and games ----------


@router.get("/systems")
def list_systems(s: Session = Depends(_session)) -> list[dict]:
    platforms = {p.slug: p for p in s.scalars(select(Platform).where(Platform.slug.in_(COUCH_SYSTEMS)))}
    out = []
    for slug in COUCH_SYSTEMS:
        p = platforms.get(slug)
        if p is None:
            continue
        count = s.scalar(select(func.count(Game.id)).where(Game.platform_id == p.id, _has_file(p))) or 0
        if count:
            out.append({"slug": p.slug, "name": p.name, "short_name": p.short_name, "game_count": count})
    return out


# Hand-picked classics for the TV's home screen, matched to the library by
# exact title (No-Intro style, as Arcadarr names games). Missing ones are skipped.
TOP_GAMES: dict[str, tuple[str, ...]] = {
    "nes": (
        "Super Mario Bros. 3",
        "Legend of Zelda, The",
        "Metroid",
        "Mega Man 2",
        "Castlevania",
        "Contra",
        "Punch-Out!!",
        "Kirby's Adventure",
        "Super Mario Bros.",
        "Ninja Gaiden",
    ),
    "snes": (
        "Super Mario World",
        "Legend of Zelda, The - A Link to the Past",
        "Super Metroid",
        "Chrono Trigger",
        "Final Fantasy III",
        "Donkey Kong Country",
        "Super Mario Kart",
        "Street Fighter II Turbo",
        "Super Mario RPG - Legend of the Seven Stars",
        "Mega Man X",
    ),
    "md": (
        "Sonic The Hedgehog 2",
        "Sonic & Knuckles + Sonic The Hedgehog 3",
        "Streets of Rage 2",
        "Gunstar Heroes",
        "Phantasy Star IV",
        "Shining Force II",
        "Castlevania - Bloodlines",
        "Contra - Hard Corps",
        "Shinobi III - Return of the Ninja Master",
        "Earthworm Jim",
    ),
    "sms": (
        "Phantasy Star",
        "Wonder Boy III - The Dragon's Trap",
        "Alex Kidd in Miracle World",
        "Sonic The Hedgehog",
        "Castle of Illusion Starring Mickey Mouse",
        "Psycho Fox",
        "Golden Axe Warrior",
        "Shinobi",
        "R-Type",
        "Fantasy Zone",
    ),
    "gg": (
        "Sonic The Hedgehog - Triple Trouble",
        "Shinobi II - The Silent Fury",
        "Gunstar Heroes",
        "Streets of Rage 2",
        "Shining Force - The Sword of Hajya",
        "Sonic The Hedgehog",
        "Shinobi",
        "Defenders of Oasis",
        "Ristar",
        "Columns",
    ),
    "gb": (
        "Legend of Zelda, The - Link's Awakening",
        "Tetris",
        "Pokemon - Red Version",
        "Super Mario Land 2 - 6 Golden Coins",
        "Metroid II - Return of Samus",
        "Kirby's Dream Land",
        "Wario Land - Super Mario Land 3",
        "Super Mario Land",
        "Final Fantasy Adventure",
        "Donkey Kong",
    ),
    "gbc": (
        "Legend of Zelda, The - Link's Awakening DX",
        "Pokemon - Gold Version",
        "Pokemon - Crystal Version",
        "Legend of Zelda, The - Oracle of Seasons",
        "Legend of Zelda, The - Oracle of Ages",
        "Super Mario Bros. Deluxe",
        "Wario Land 3",
        "Shantae",
        "Metal Gear Solid",
        "Dragon Warrior III",
    ),
    "gba": (
        "Legend of Zelda, The - The Minish Cap",
        "Metroid Fusion",
        "Castlevania - Aria of Sorrow",
        "Pokemon - Emerald Version",
        "Advance Wars",
        "Golden Sun",
        "Mario & Luigi - Superstar Saga",
        "Metroid - Zero Mission",
        "Fire Emblem",
        "Legend of Zelda, The - A Link to the Past & Four Swords",
    ),
    "pcengine": (
        "Bonk's Adventure",
        "Blazing Lazers",
        "Ninja Spirit",
        "Devil's Crush",
        "Bomberman '93",
        "Military Madness",
        "Air Zonk",
        "Soldier Blade",
        "Neutopia",
        "Splatterhouse",
    ),
    "a2600": (
        "Pitfall! - Pitfall Harry's Jungle Adventure",
        "Adventure",
        "River Raid",
        "Space Invaders",
        "Yars' Revenge",
        "Missile Command",
        "Asteroids",
        "Kaboom!",
        "H.E.R.O.",
        "Ms. Pac-Man",
    ),
}


@router.get("/systems/{slug}/top")
def top_games(slug: str, s: Session = Depends(_session)) -> dict:
    """The system's hand-picked top games that the library has, in list order."""
    p = _couch_platform(s, slug)
    wanted = TOP_GAMES.get(p.slug, ())
    if not wanted:
        return {"items": []}
    games = s.scalars(
        select(Game)
        .where(
            Game.platform_id == p.id,
            func.lower(Game.title).in_([t.lower() for t in wanted]),
            _has_file(p),
        )
        .order_by(Game.id)
        .options(selectinload(Game.editions))
    ).all()
    by_title: dict[str, Game] = {}
    for g in games:
        by_title.setdefault(g.title.lower(), g)
    items = []
    for title in wanted:
        g = by_title.get(title.lower())
        if g is not None and _pick_edition(g, p) is not None:
            items.append(_item(s, g, p))
    return {"items": items}


@router.get("/systems/{slug}/games")
def list_games(
    slug: str,
    q: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=100, ge=1, le=500),
    s: Session = Depends(_session),
) -> dict:
    p = _couch_platform(s, slug)
    conds = [Game.platform_id == p.id, _has_file(p)]
    if q and q.strip():
        conds.append(func.lower(Game.title).contains(q.strip().lower(), autoescape=True))
    total = s.scalar(select(func.count(Game.id)).where(*conds)) or 0
    games = s.scalars(
        select(Game)
        .where(*conds)
        .order_by(func.lower(Game.title), Game.id)
        .offset((page - 1) * size)
        .limit(size)
        .options(selectinload(Game.editions))
    ).all()
    return {"items": [_item(s, g, p) for g in games], "total": total}


@router.get("/games/{game_id}")
def game_detail(game_id: int, s: Session = Depends(_session)) -> dict:
    g, p, ed = _couch_game(s, game_id)
    info, _ = _rom_info(s, ed, p)
    return {
        "id": g.id,
        "title": g.title,
        "year": _year(g),
        "system": p.slug,
        "description": g.description,
        "developer": g.developer,
        "publisher": g.publisher,
        "genres": list(g.genres or []),
        "players": None,  # Arcadarr doesn't record player counts yet
        "cover": _cover(g),
        "file": {"name": info.name, "size": info.size, "sha1": info.sha1},
    }


def _etag_matches(request: Request, sha1: str) -> bool:
    header = request.headers.get("if-none-match")
    if not header:
        return False
    tags = {t.strip().removeprefix("W/").strip('"') for t in header.split(",")}
    return sha1 in tags or "*" in tags


def _attachment(name: str) -> str:
    return f"attachment; filename*=UTF-8''{quote(name)}"


@router.get("/games/{game_id}/rom")
def game_rom(game_id: int, request: Request) -> Response:
    """The ROM's bytes. For a zip (or a 7z, when py7zr is installed) the
    first file inside with one of the system's extensions."""
    with SessionLocal() as s:
        _, p, ed = _couch_game(s, game_id)
        is_archive = Path(ed.file_path).suffix.lower() in _archive_exts()
        info, data = _rom_info(s, ed, p, want_bytes=is_archive)
    etag = f'"{info.sha1}"'
    if _etag_matches(request, info.sha1):
        return Response(status_code=304, headers={"ETag": etag})
    headers = {"ETag": etag, "Content-Disposition": _attachment(info.name), "Cache-Control": "private"}
    if data is not None:
        return Response(content=data, media_type="application/octet-stream", headers=headers)
    return FileResponse(info.path, media_type="application/octet-stream", headers=headers)


@router.get("/games/{game_id}/cover")
def game_cover(game_id: int) -> Response:
    """The game's box art, as ``GET /api/games/{id}/cover`` serves it."""
    return games_api.get_cover(game_id)


# ---------- profiles ----------

_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    color: str = "#888888"
    avatar: str = Field(default="", max_length=64)
    pin: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError(tr("name can't be blank"))
        return v

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        if not _COLOR.match(v):
            raise ValueError(tr("color must be a hex colour like #3366ff"))
        return v.lower()


class ProfilePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    color: str | None = Field(default=None, max_length=16)
    avatar: str | None = Field(default=None, max_length=64)
    pin: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return None if v is None else ProfileIn._name(v)

    @field_validator("color")
    @classmethod
    def _color(cls, v: str | None) -> str | None:
        return None if v is None else ProfileIn._color(v)


class UnlockIn(BaseModel):
    pin: str = Field(default="", max_length=64)


def _profile_out(p: CouchProfile) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "color": p.color,
        "avatar": p.avatar or "",
        "has_pin": p.pin_hash is not None,
        "created_at": _iso(p.created_at),
    }


def _get_profile(s: Session, pid: int) -> CouchProfile:
    p = s.get(CouchProfile, pid)
    if p is None:
        raise HTTPException(status_code=404, detail=tr("Profile not found"))
    return p


def _name_taken(s: Session, name: str, exclude_id: int | None = None) -> bool:
    q = select(CouchProfile.id).where(CouchProfile.name_key == name.lower())
    if exclude_id is not None:
        q = q.where(CouchProfile.id != exclude_id)
    return s.scalar(q) is not None


@router.get("/profiles")
def list_profiles(s: Session = Depends(_session)) -> list[dict]:
    rows = s.scalars(select(CouchProfile).order_by(CouchProfile.created_at, CouchProfile.id)).all()
    return [_profile_out(p) for p in rows]


@router.post("/profiles", status_code=201)
def create_profile(payload: ProfileIn, s: Session = Depends(_session)) -> dict:
    if _name_taken(s, payload.name):
        raise HTTPException(status_code=409, detail=tr("A profile with that name already exists"))
    p = CouchProfile(
        name=payload.name,
        name_key=payload.name.lower(),
        color=payload.color,
        avatar=payload.avatar,
        pin_hash=security.hash_password(payload.pin) if payload.pin else None,
    )
    s.add(p)
    try:
        s.commit()
    except IntegrityError as e:
        s.rollback()
        raise HTTPException(status_code=409, detail=tr("A profile with that name already exists")) from e
    return _profile_out(p)


@router.patch("/profiles/{pid}")
def patch_profile(pid: int, payload: ProfilePatch, s: Session = Depends(_session)) -> dict:
    p = _get_profile(s, pid)
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        if _name_taken(s, payload.name, exclude_id=p.id):
            raise HTTPException(status_code=409, detail=tr("A profile with that name already exists"))
        p.name = payload.name
        p.name_key = payload.name.lower()
    if "color" in fields and payload.color is not None:
        p.color = payload.color
    if "avatar" in fields:
        p.avatar = payload.avatar or ""
    if "pin" in fields:  # null takes the PIN off
        p.pin_hash = security.hash_password(payload.pin) if payload.pin else None
    try:
        s.commit()
    except IntegrityError as e:
        s.rollback()
        raise HTTPException(status_code=409, detail=tr("A profile with that name already exists")) from e
    return _profile_out(p)


@router.delete("/profiles/{pid}", status_code=204)
def delete_profile(pid: int, s: Session = Depends(_session)) -> Response:
    """Deletes the profile with its saves (files too) and play history."""
    p = _get_profile(s, pid)
    for row in s.scalars(select(CouchSave).where(CouchSave.profile_id == pid)).all():
        s.delete(row)
    for row in s.scalars(select(CouchPlay).where(CouchPlay.profile_id == pid)).all():
        s.delete(row)
    s.delete(p)
    s.commit()
    shutil.rmtree(_saves_root() / str(pid), ignore_errors=True)
    return Response(status_code=204)


@router.post("/profiles/{pid}/unlock")
def unlock_profile(pid: int, payload: UnlockIn = Body(...), s: Session = Depends(_session)) -> dict:
    p = _get_profile(s, pid)
    if p.pin_hash is None or security.verify_password(payload.pin, p.pin_hash):
        return {"ok": True}
    raise HTTPException(status_code=403, detail=tr("Wrong PIN"))


# ---------- saves ----------


def _saves_root() -> Path:
    return settings.data_dir / "couch" / "saves"


def _save_dir(pid: int, gid: int) -> Path:
    return _saves_root() / str(pid) / str(gid)


def _check_slot(kind: str, slot: int) -> None:
    if kind not in SAVE_KINDS:
        raise HTTPException(status_code=422, detail=tr("kind must be 'sram' or 'state'"))
    if kind == "sram" and slot != 0:
        raise HTTPException(status_code=422, detail=tr("sram saves always use slot 0"))
    if kind == "state" and slot not in STATE_SLOTS:
        raise HTTPException(status_code=422, detail=tr("state slots are 0-3, or 99 for the auto save"))


def _save_paths(pid: int, gid: int, kind: str, slot: int) -> tuple[Path, Path]:
    d = _save_dir(pid, gid)
    return d / f"{kind}-{slot}.bin", d / f"{kind}-{slot}.png"


def _save_out(row: CouchSave) -> dict:
    shot = None
    if row.has_screenshot:
        base = f"/api/couch/profiles/{row.profile_id}/games/{row.game_id}/saves"
        shot = url_base.prefix(f"{base}/{row.kind}/{row.slot}/screenshot")
    return {
        "profile_id": row.profile_id,
        "game_id": row.game_id,
        "kind": row.kind,
        "slot": row.slot,
        "size": row.size,
        "sha1": row.sha1,
        "updated_at": _iso(row.updated_at),
        "has_screenshot": bool(row.has_screenshot),
        "screenshot": shot,
    }


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


async def _read_body(request: Request, limit: int, what: str) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(
            status_code=413, detail=tr("{what} is bigger than {value} KB", what=what, value=limit // 1024)
        )
    buf = bytearray()
    async for chunk in request.stream():
        buf.extend(chunk)
        if len(buf) > limit:
            raise HTTPException(
                status_code=413, detail=tr("{what} is bigger than {value} KB", what=what, value=limit // 1024)
            )
    return bytes(buf)


def _check_png(data: bytes) -> None:
    if len(data) > MAX_SCREENSHOT_BYTES:
        raise HTTPException(status_code=413, detail=tr("Screenshot is bigger than 512 KB"))
    if not data.startswith(PNG_MAGIC):
        raise HTTPException(status_code=400, detail=tr("Screenshot must be a PNG"))


def _decode_screenshot(header: str | None) -> bytes | None:
    if header is None:
        return None
    raw = header.strip()
    if raw.startswith("data:"):
        raw = raw.split(",", 1)[-1]
    # Base64 of 512 KB is about 683 KB; refuse anything far past that unread.
    if len(raw) > (MAX_SCREENSHOT_BYTES * 4) // 3 + 8:
        raise HTTPException(status_code=413, detail=tr("Screenshot is bigger than 512 KB"))
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(status_code=400, detail=tr("X-Screenshot must be base64")) from e
    _check_png(data)
    return data


def _check_owner(s: Session, pid: int, gid: int) -> None:
    _get_profile(s, pid)
    if s.get(Game, gid) is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))


def _find_save(s: Session, pid: int, gid: int, kind: str, slot: int) -> CouchSave | None:
    return s.scalar(
        select(CouchSave).where(
            CouchSave.profile_id == pid,
            CouchSave.game_id == gid,
            CouchSave.kind == kind,
            CouchSave.slot == slot,
        )
    )


def _write_save(pid: int, gid: int, kind: str, slot: int, data: bytes, shot: bytes | None) -> dict:
    with SessionLocal() as s:
        _check_owner(s, pid, gid)
        save_path, shot_path = _save_paths(pid, gid, kind, slot)
        _atomic_write(save_path, data)
        if shot is not None:
            _atomic_write(shot_path, shot)
        else:  # an old picture would show the wrong moment
            shot_path.unlink(missing_ok=True)
        row = _find_save(s, pid, gid, kind, slot)
        if row is None:
            row = CouchSave(profile_id=pid, game_id=gid, kind=kind, slot=slot)
            s.add(row)
        row.size = len(data)
        # (a save's change check the TV compares (not a secret, not a password))
        # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
        row.sha1 = hashlib.sha1(data, usedforsecurity=False).hexdigest()
        row.has_screenshot = shot is not None
        row.updated_at = _utcnow()
        try:
            s.commit()
        except IntegrityError:  # the same slot written twice at once
            s.rollback()
            row = _find_save(s, pid, gid, kind, slot)
            row.size = len(data)
            # (a save's change check the TV compares (not a secret, not a password))
            # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
            row.sha1 = hashlib.sha1(data, usedforsecurity=False).hexdigest()
            row.has_screenshot = shot is not None
            row.updated_at = _utcnow()
            s.commit()
        return _save_out(row)


@router.get("/profiles/{pid}/games/{gid}/saves")
def list_saves(pid: int, gid: int, s: Session = Depends(_session)) -> list[dict]:
    _check_owner(s, pid, gid)
    rows = s.scalars(
        select(CouchSave)
        .where(CouchSave.profile_id == pid, CouchSave.game_id == gid)
        .order_by(CouchSave.kind, CouchSave.slot)
    ).all()
    return [_save_out(r) for r in rows]


# The save's own limit (MAX_SAVE_BYTES) answers first, in its own words.
@router.put("/profiles/{pid}/games/{gid}/saves/{kind}/{slot}", max_body_size=MAX_SAVE_BYTES + 1024 * 1024)
async def put_save(pid: int, gid: int, kind: str, slot: int, request: Request) -> dict:
    """Raw body, at most 16 MB. ``X-Screenshot`` may carry a base64 PNG."""
    _check_slot(kind, slot)
    shot = _decode_screenshot(request.headers.get("x-screenshot"))
    data = await _read_body(request, MAX_SAVE_BYTES, "Save")
    if not data:
        raise HTTPException(status_code=400, detail=tr("Empty save"))
    return await run_in_threadpool(_write_save, pid, gid, kind, slot, data, shot)


@router.get("/profiles/{pid}/games/{gid}/saves/{kind}/{slot}")
def get_save(pid: int, gid: int, kind: str, slot: int, request: Request) -> Response:
    _check_slot(kind, slot)
    with SessionLocal() as s:
        row = _find_save(s, pid, gid, kind, slot)
    save_path, _ = _save_paths(pid, gid, kind, slot)
    if row is None or not save_path.is_file():
        raise HTTPException(status_code=404, detail=tr("No save in that slot"))
    etag = f'"{row.sha1}"'
    if _etag_matches(request, row.sha1):
        return Response(status_code=304, headers={"ETag": etag})
    return FileResponse(
        save_path, media_type="application/octet-stream", headers={"ETag": etag, "Cache-Control": "no-cache"}
    )


@router.get("/profiles/{pid}/games/{gid}/saves/{kind}/{slot}/screenshot")
def get_save_screenshot(pid: int, gid: int, kind: str, slot: int) -> Response:
    _check_slot(kind, slot)
    _, shot_path = _save_paths(pid, gid, kind, slot)
    if not shot_path.is_file():
        raise HTTPException(status_code=404, detail=tr("No screenshot for that save"))
    return FileResponse(shot_path, media_type="image/png", headers={"Cache-Control": "no-cache"})


def _write_screenshot(pid: int, gid: int, kind: str, slot: int, shot: bytes) -> dict:
    with SessionLocal() as s:
        row = _find_save(s, pid, gid, kind, slot)
        if row is None:
            raise HTTPException(status_code=404, detail=tr("No save in that slot"))
        _, shot_path = _save_paths(pid, gid, kind, slot)
        _atomic_write(shot_path, shot)
        row.has_screenshot = True
        s.commit()
        return _save_out(row)


@router.put("/profiles/{pid}/games/{gid}/saves/{kind}/{slot}/screenshot")
async def put_save_screenshot(pid: int, gid: int, kind: str, slot: int, request: Request) -> dict:
    """The save's picture as a raw PNG body (at most 512 KB). For proxies
    that refuse a big ``X-Screenshot`` header. Send it after the save."""
    _check_slot(kind, slot)
    shot = await _read_body(request, MAX_SCREENSHOT_BYTES, "Screenshot")
    _check_png(shot)
    return await run_in_threadpool(_write_screenshot, pid, gid, kind, slot, shot)


@router.delete("/profiles/{pid}/games/{gid}/saves/{kind}/{slot}", status_code=204)
def delete_save(pid: int, gid: int, kind: str, slot: int, s: Session = Depends(_session)) -> Response:
    _check_slot(kind, slot)
    row = _find_save(s, pid, gid, kind, slot)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("No save in that slot"))
    s.delete(row)
    s.commit()
    for path in _save_paths(pid, gid, kind, slot):
        path.unlink(missing_ok=True)
    return Response(status_code=204)


# ---------- recently played ----------


class PlayedIn(BaseModel):
    game_id: int
    seconds: int = Field(default=0, ge=0, le=7 * 24 * 3600)


def _play_out(row: CouchPlay) -> dict:
    return {
        "profile_id": row.profile_id,
        "game_id": row.game_id,
        "last_played_at": _iso(row.last_played_at),
        "play_count": row.play_count,
        "seconds_played": row.seconds_played,
    }


@router.post("/profiles/{pid}/played")
def record_played(pid: int, payload: PlayedIn, s: Session = Depends(_session)) -> dict:
    _check_owner(s, pid, payload.game_id)
    for attempt in range(2):
        row = s.get(CouchPlay, (pid, payload.game_id))
        if row is None:
            row = CouchPlay(profile_id=pid, game_id=payload.game_id, play_count=0, seconds_played=0)
            s.add(row)
        row.play_count = (row.play_count or 0) + 1
        row.seconds_played = (row.seconds_played or 0) + payload.seconds
        row.last_played_at = _utcnow()
        try:
            s.commit()
            break
        except IntegrityError:  # first play recorded twice at once
            s.rollback()
            if attempt:
                raise
    return _play_out(row)


@router.get("/profiles/{pid}/recent")
def recent(
    pid: int,
    limit: int = Query(default=10, ge=1, le=100),
    system: str | None = Query(default=None, max_length=32),
    s: Session = Depends(_session),
) -> dict:
    """Games this profile played, newest first, shaped like the game list
    (plus ``last_played_at``, ``play_count`` and ``seconds_played``)."""
    _get_profile(s, pid)
    rows = s.execute(
        select(CouchPlay, Game, Platform)
        .join(Game, Game.id == CouchPlay.game_id)
        .join(Platform, Platform.id == Game.platform_id)
        .where(
            CouchPlay.profile_id == pid,
            Platform.slug.in_(COUCH_SYSTEMS if system is None else [x for x in COUCH_SYSTEMS if x == system]),
        )
        .order_by(CouchPlay.last_played_at.desc(), CouchPlay.game_id.desc())
        .options(selectinload(Game.editions))
    ).all()
    items = []
    for play, g, p in rows:
        if _pick_edition(g, p) is None:
            continue
        item = _item(s, g, p)
        item.update(
            system=p.slug,
            last_played_at=_iso(play.last_played_at),
            play_count=play.play_count,
            seconds_played=play.seconds_played,
        )
        items.append(item)
        if len(items) >= limit:
            break
    return {"items": items, "total": len(items)}
