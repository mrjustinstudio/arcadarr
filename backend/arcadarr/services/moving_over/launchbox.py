"""Moving over from LaunchBox.

LaunchBox (Windows) keeps XML files, no API:
- ``LaunchBox\\Data\\Platforms\\<platform>.xml``: one ``<Game>`` each, with
  ``ID``, ``Title``, ``Platform``, ``ApplicationPath`` (often relative to
  the LaunchBox folder), ``Favorite``, ``PlayCount``, ``LastPlayedDate``,
  ``PlayTime`` (seconds) and ``StarRating`` (0-5, the person's own);
- ``LaunchBox\\Data\\Playlists\\<name>.xml``: a ``<Playlist>`` with its
  ``Name``, and ``<PlaylistGame>`` entries naming a ``GameId``.

Brought: games, files, favourites, playlists (as collections; an
auto-populating playlist brings the games its file lists) and play counts.
Listed as not brought, with values: star rating, notes, completed, hidden,
broken, status. ``CommunityStarRating`` isn't the person's and is left out.

Paths: ``launchbox_dir`` is the LaunchBox folder as Arcadarr sees it (for
relative paths). For full paths, ``their_rom_dir`` (``D:\\ROMs``) becomes
``rom_dir`` (``/roms``).
"""

from __future__ import annotations

import ntpath
import os
from datetime import datetime
from pathlib import Path, PurePosixPath

from sqlalchemy import select

from ...db import SessionLocal
from ...models import Platform
from ...words import tr
from . import Found, Leftover, Read
from .safe_files import UnsafeFile, read_entries

SOURCE = "LaunchBox"

# LaunchBox's platform names → Arcadarr's systems.
PLATFORMS = {
    "nintendo entertainment system": "nes",
    "super nintendo entertainment system": "snes",
    "nintendo 64": "n64",
    "nintendo game boy": "gb",
    "nintendo game boy color": "gbc",
    "nintendo game boy advance": "gba",
    "nintendo ds": "nds",
    "nintendo 3ds": "3ds",
    "nintendo gamecube": "gamecube",
    "nintendo wii": "wii",
    "nintendo wii u": "wiiu",
    "nintendo switch": "switch",
    "nintendo virtual boy": "vboy",
    "nintendo famicom disk system": "famicom_fds",
    "nintendo game & watch": "gameandwatch",
    "sony playstation": "ps1",
    "sony playstation 2": "ps2",
    "sony psp": "psp",
    "sega genesis": "md",
    "sega mega drive": "md",
    "sega master system": "sms",
    "sega game gear": "gg",
    "sega cd": "megacd",
    "sega 32x": "32x",
    "sega saturn": "saturn",
    "sega dreamcast": "dreamcast",
    "sega sg-1000": "sg1000",
    "atari 2600": "a2600",
    "atari 5200": "a5200",
    "atari 7800": "a7800",
    "atari lynx": "lynx",
    "atari jaguar": "jaguar",
    "atari 800": "atari800",
    "atari st": "atarist",
    "arcade": "arcade",
    "mame": "arcade",
    "nec turbografx-16": "pcengine",
    "nec turbografx-cd": "pcecd",
    "nec pc-fx": "pcfx",
    "snk neo geo aes": "neogeo",
    "snk neo geo mvs": "neogeo",
    "snk neo geo cd": "neogeocd",
    "snk neo geo pocket": "ngp",
    "snk neo geo pocket color": "ngpc",
    "wonderswan": "ws",
    "wonderswan color": "wsc",
    "colecovision": "coleco",
    "mattel intellivision": "intellivision",
    "magnavox odyssey 2": "odyssey2",
    "commodore 64": "c64",
    "commodore amiga": "amiga",
    "sinclair zx spectrum": "zx",
    "microsoft msx": "msx",
    "apple ii": "appleii",
    "ms-dos": "dos",
    "3do interactive multiplayer": "3do",
    "gce vectrex": "vectrex",
    "scummvm": "scummvm",
}
NOT_BROUGHT = {
    "StarRating": "star rating",
    "Notes": "notes",
    "Completed": "completed",
    "Hide": "hidden",
    "Broken": "broken",
    "Status": "status",
}
GAME_FIELDS = {
    "Title", "Platform", "ApplicationPath", "ID", "Favorite", "PlayCount", "LastPlayedDate", "PlayTime",
    *NOT_BROUGHT,
}  # fmt: skip
PLAYLIST_FIELDS = {"Name", "GameId", "GameTitle", "GamePlatform"}
_FALSE = {"", "false", "0", "no"}


def wanted(name: str) -> bool:
    """The files of a zip this importer reads."""
    parts = [p.lower() for p in PurePosixPath(name).parts]
    return name.lower().endswith(".xml") and len(parts) >= 2 and parts[-2] in ("platforms", "playlists")


def _text(el, tag: str) -> str:
    child = el.find(tag)
    return (child.text or "").strip() if child is not None and child.text else ""


def _int(value: str) -> int:
    try:
        return max(0, int(float(value)))
    except (ValueError, OverflowError):  # "inf" is an OverflowError
        return 0


def _date(value: str) -> datetime | None:
    """LaunchBox writes 2024-12-24T15:30:00.1234567-05:00; kept as local time."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value[:19])
    except ValueError:
        return None


def _is_windows_abs(p: str) -> bool:
    return len(p) > 2 and p[1] == ":" and p[2] in "\\/" or p.startswith("\\\\")


class _Paths:
    def __init__(self, launchbox_dir: str | None, rom_dir: str | None, their_rom_dir: str | None):
        self.lb = launchbox_dir.rstrip("/\\") if launchbox_dir else None
        self.ours = rom_dir.rstrip("/\\") if rom_dir else None
        self.theirs = ntpath.normpath(their_rom_dir).rstrip("\\") if their_rom_dir else None

    def __call__(self, raw: str) -> str | None:
        if not raw:
            return None
        if _is_windows_abs(raw) or raw.startswith("/"):
            if self.theirs and self.ours:
                p = ntpath.normpath(raw)
                if p.lower() == self.theirs.lower() or p.lower().startswith(self.theirs.lower() + "\\"):
                    rest = [x for x in p[len(self.theirs) :].split("\\") if x]
                    return os.path.normpath(os.path.join(self.ours, *rest))
            return None if _is_windows_abs(raw) and os.sep == "/" else os.path.normpath(raw)
        if not self.lb:
            return None
        parts = [x for x in raw.replace("\\", "/").split("/") if x and x != "."]
        return os.path.normpath(os.path.join(self.lb, *parts))


def _data_dir(root: Path) -> Path:
    """LaunchBox's Data folder: ``root`` itself, ``root/Data``, or one
    folder down (a zip of the LaunchBox folder)."""
    for d in (root, root / "Data", *[c / "Data" for c in _subdirs(root)], *_subdirs(root)):
        if (d / "Platforms").is_dir():
            return d
    raise UnsafeFile(tr("No Platforms folder was found. Choose LaunchBox's folder (or its Data folder)."))


def _subdirs(path: Path) -> list[Path]:
    try:
        return sorted(p for p in path.iterdir() if p.is_dir() and not p.is_symlink())
    except OSError:
        return []


def read(
    root: Path,
    *,
    launchbox_dir: str | None,
    rom_dir: str | None = None,
    their_rom_dir: str | None = None,
) -> Read:
    with SessionLocal() as s:
        known = set(s.scalars(select(Platform.slug)))
    data = _data_dir(root)
    paths = _Paths(launchbox_dir, rom_dir, their_rom_dir)
    games: list[Found] = []
    leftovers: list[Leftover] = []
    by_id: dict[str, Found] = {}
    for xml in sorted((data / "Platforms").glob("*.xml")):
        try:
            entries = read_entries(xml, {"Game"}, GAME_FIELDS)
        except UnsafeFile as e:
            leftovers.append(Leftover("", xml.stem, "platform file", xml.name, str(e)))
            continue
        for el in entries:
            title = _text(el, "Title")
            if not title:
                continue
            label = _text(el, "Platform") or xml.stem
            slug = PLATFORMS.get(label.lower())
            slug = slug if slug in known else None
            raw = _text(el, "ApplicationPath")
            gid = _text(el, "ID") or f"{label}:{title}:{raw}"
            f = Found(
                key=gid,
                title=title,
                system=slug,
                system_label=label,
                path=paths(raw),
                source_path=raw or None,
                favourite=_text(el, "Favorite").lower() == "true",
                play_count=_int(_text(el, "PlayCount")),
                last_played=_date(_text(el, "LastPlayedDate")),
                seconds_played=_int(_text(el, "PlayTime")),
            )
            for tag, what in NOT_BROUGHT.items():
                value = _text(el, tag)
                if value.lower() not in _FALSE:
                    f.not_brought[what] = value[:200]
            if raw and f.path is None:
                leftovers.append(
                    Leftover(
                        title, label, "file", raw, "a full path: give the ROM folder as LaunchBox saw it"
                    )
                )
            games.append(f)
            by_id[gid.lower()] = f
    playlists = data / "Playlists"
    for xml in sorted(playlists.glob("*.xml")) if playlists.is_dir() else []:
        try:
            entries = read_entries(xml, {"Playlist", "PlaylistGame"}, PLAYLIST_FIELDS)
        except UnsafeFile as e:
            leftovers.append(Leftover("", "", "playlist", xml.name, str(e)))
            continue
        head = next((e for e in entries if e.tag == "Playlist"), None)
        name = (_text(head, "Name") if head is not None else "") or xml.stem
        for pg in (e for e in entries if e.tag == "PlaylistGame"):
            gid = _text(pg, "GameId").lower()
            f = by_id.get(gid)
            if f is None:
                leftovers.append(
                    Leftover(
                        _text(pg, "GameTitle"),
                        _text(pg, "GamePlatform"),
                        f"playlist “{name}”",
                        gid,
                        "not in the game list",
                    )
                )
                continue
            if name not in f.collections:
                f.collections.append(name)
    return Read(source=SOURCE, games=games, leftovers=leftovers)
