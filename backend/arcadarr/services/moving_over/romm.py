"""Moving over from RomM, through its API.

The person gives RomM's address and a read-only client token (scopes
roms.read, platforms.read, roms.user.read, collections.read). The token is
used for this one read: it's never saved, logged or shown, and it's taken
out of any error message.

- ``GET /api/roms`` (paged): each ROM's name, file (``fs_path`` +
  ``fs_name``), system (``platform_fs_slug`` / ``platform_slug``),
  checksums (``sha1_hash``) and the person's ``rom_user`` (last played,
  rating, hidden, status...).
- ``GET /api/collections``: each collection's ``name`` and ``rom_ids``;
  ``is_favorite`` marks the favourites one.

Brought: games, files (``rom_dir`` is RomM's library folder as Arcadarr
sees it), favourites, collections, last played (RomM keeps no play count).
Matching uses RomM's SHA-1 first. Listed as not brought, with values:
rating, hidden, difficulty, completion, status, backlog, now playing.
"""

from __future__ import annotations

import os
import time
from datetime import datetime
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select

from ... import outside_json
from ...db import SessionLocal
from ...models import Platform
from ...words import tr
from .. import reach
from ..library_scan import folder_platform_slug
from . import Found, Leftover, Read
from .safe_files import UnsafeFile

SOURCE = "RomM"
PAGE = 250
MAX_ROMS = 500_000
TIMEOUT = 30.0
MAX_ANSWER_BYTES = 64 * 1024**2  # one page of ROMs, or the collections
MAX_READ_SECONDS = 30 * 60  # the whole read, every page together

# RomM's IGDB-style platform slugs that aren't folder names Arcadarr
# already knows (those go through folder_platform_slug first).
SLUGS = {
    "ps": "ps1",
    "psx": "ps1",
    "genesis-slash-megadrive": "md",
    "gamegear": "gg",
    "segacd": "megacd",
    "sega32": "32x",
    "dc": "dreamcast",
    "ngc": "gamecube",
    "virtualboy": "vboy",
    "fds": "famicom_fds",
    "atari2600": "a2600",
    "atari5200": "a5200",
    "atari7800": "a7800",
    "atari8bit": "atari800",
    "atari-st": "atarist",
    "turbografx16--1": "pcengine",
    "turbografx-16-slash-pc-engine-cd": "pcecd",
    "pc-fx": "pcfx",
    "neogeoaes": "neogeo",
    "neogeomvs": "neogeo",
    "neo-geo-cd": "neogeocd",
    "neo-geo-pocket": "ngp",
    "neo-geo-pocket-color": "ngpc",
    "wonderswan": "ws",
    "wonderswan-color": "wsc",
    "odyssey-2-slash-videopac-g7000": "odyssey2",
    "zxs": "zx",
    "g-and-w": "gameandwatch",
    "colecovision": "coleco",
}
NOT_BROUGHT = {
    "rating": "rating",
    "hidden": "hidden",
    "difficulty": "difficulty",
    "completion": "completion",
    "status": "status",
    "backlogged": "backlog",
    "now_playing": "now playing",
}


class RommError(UnsafeFile):
    """RomM couldn't be read; the message never holds the token."""


def check_address(address: str) -> str:
    a = (address or "").strip().rstrip("/")
    parts = urlsplit(a)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise RommError(tr("RomM's address starts with http:// or https://, like http://romm:8080."))
    return a


def _str(value) -> str:
    """A word from RomM's answer: only a string or a number counts, so a
    list or an object where a word should be is ignored."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    return str(value)[:2000]


def _id(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return None


def _dicts(value) -> list[dict]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _system(rom: dict, known: set[str]) -> str | None:
    for key in ("platform_fs_slug", "platform_slug"):
        value = _str(rom.get(key)).strip().lower()
        if not value:
            continue
        slug = folder_platform_slug(value, known) or SLUGS.get(value)
        if slug in known:
            return slug
    return None


def _date(value) -> datetime | None:
    if not value:
        return None
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.replace(tzinfo=None)


def _path(rom: dict, rom_dir: str | None) -> str | None:
    rel = _str(rom.get("full_path")) or "/".join(
        x for x in (_str(rom.get("fs_path")), _str(rom.get("fs_name"))) if x
    )
    if not rel or not rom_dir:
        return None
    parts = [x for x in str(rel).replace("\\", "/").split("/") if x and x not in (".", "..")]
    return os.path.normpath(os.path.join(rom_dir, *parts)) if parts else None


def _get(client: httpx.Client, url: str, params: dict | None, token: str, deadline: float):
    if time.monotonic() > deadline:
        raise RommError(tr("Reading RomM took too long. Try again, or move over in parts."))
    try:
        with client.stream("GET", url, params=params) as r:
            if r.status_code in (401, 403):
                raise RommError(
                    tr(
                        "RomM refused the token. "
                        "Make a client token with read access to ROMs and collections."
                    )
                )
            if r.status_code >= 400:
                raise RommError(tr("RomM answered {status_code}.", status_code=r.status_code))
            body = bytearray()
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > MAX_ANSWER_BYTES:
                    raise RommError(tr("RomM's answer was too big to read."))
                if time.monotonic() > deadline:
                    raise RommError(tr("Reading RomM took too long. Try again, or move over in parts."))
    except reach.SEND_ERRORS as e:
        raise RommError(
            tr("Arcadarr couldn't reach RomM ({error}).", error=type(e).__name__).replace(token, "…")
        ) from None
    try:
        return outside_json.loads(bytes(body))
    except ValueError:  # outside_json refuses very deep nesting as a ValueError
        raise RommError(tr("RomM's answer wasn't readable. Is the address RomM's?")) from None


def read(
    address: str, token: str, *, rom_dir: str | None, transport: httpx.BaseTransport | None = None
) -> Read:
    base = check_address(address)
    if not (token or "").strip():
        raise RommError(tr("Paste a RomM client token."))
    with SessionLocal() as s:
        known = set(s.scalars(select(Platform.slug)))
    games: list[Found] = []
    leftovers: list[Leftover] = []
    by_id: dict[int, Found] = {}
    headers = {"Authorization": f"Bearer {token.strip()}", "Accept": "application/json"}
    with httpx.Client(
        headers=headers, timeout=TIMEOUT, transport=transport, follow_redirects=False
    ) as client:
        deadline = time.monotonic() + MAX_READ_SECONDS
        offset = 0
        while offset < MAX_ROMS:
            page = _get(client, f"{base}/api/roms", {"limit": PAGE, "offset": offset}, token, deadline)
            items = _dicts(page.get("items") if isinstance(page, dict) else page)
            for rom in items:
                rid = _id(rom.get("id"))
                title = _str(rom.get("name")) or _str(rom.get("fs_name_no_ext")) or _str(rom.get("fs_name"))
                if rid is None or not title:
                    continue
                label = _str(rom.get("platform_name")) or _str(rom.get("platform_slug"))
                user = rom.get("rom_user") if isinstance(rom.get("rom_user"), dict) else {}
                f = Found(
                    key=f"romm:{rid}",
                    title=title,
                    system=_system(rom, known),
                    system_label=label,
                    path=_path(rom, rom_dir),
                    source_path=_str(rom.get("full_path")) or _str(rom.get("fs_name")) or None,
                    sha1=_str(rom.get("sha1_hash")) or None,
                    last_played=_date(user.get("last_played")),
                )
                for field, what in NOT_BROUGHT.items():
                    value = user.get(field)
                    if value not in (None, "", False, 0) and isinstance(value, (str, int, float, bool)):
                        f.not_brought[what] = str(value)[:200]
                games.append(f)
                by_id[rid] = f
            total = _id(page.get("total")) if isinstance(page, dict) else None
            offset += PAGE
            if not items or (total is not None and offset >= total) or isinstance(page, list):
                break
        colls = _get(client, f"{base}/api/collections", None, token, deadline)
        for c in _dicts(
            colls if isinstance(colls, list) else (colls.get("items") if isinstance(colls, dict) else None)
        ):
            name = "Favourites" if c.get("is_favorite") is True else _str(c.get("name")).strip()[:200]
            if not name:
                continue
            ids = c.get("rom_ids") if isinstance(c.get("rom_ids"), list) else []
            for rid in (_id(x) for x in ids):
                if rid is None:
                    continue
                f = by_id.get(rid)
                if f is None:
                    leftovers.append(
                        Leftover("", "", f"collection “{name}”", f"RomM ROM {rid}", "not in RomM's ROM list")
                    )
                elif name == "Favourites":
                    f.favourite = True
                elif name not in f.collections:
                    f.collections.append(name)
    return Read(source=SOURCE, games=games, leftovers=leftovers)
