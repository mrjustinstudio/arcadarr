"""Moving over from ES-DE (EmulationStation Desktop Edition).

ES-DE has no API; it keeps plain files:
- ``ES-DE/gamelists/<system>/gamelist.xml`` (or a gamelist beside the ROMs,
  ``<ROMs>/<system>/gamelist.xml``): one ``<game>`` per ROM, with ``<path>``
  (``./Game.sfc``, from that system's ROM folder), ``<favorite>``,
  ``<playcount>`` and ``<lastplayed>`` (``20241224T153000``);
- ``ES-DE/collections/custom-<name>.cfg``: one ROM path per line, starting
  ``%ROMPATH%/<system>/``.

Brought: the games, where their files are, favourites (the "Favourites"
collection), custom collections and play counts. Listed as not brought,
with their values: rating (ES-DE can't tell the person's own from the
scraped one), hidden, kid game, completed, broken, sort name, alternative
emulator. Its media folder isn't read here (Arcadarr already reads it for
covers), nor its automatic collections.

``their_rom_dir`` is ES-DE's ROM folder as ES-DE had it (only needed for
absolute paths); ``rom_dir`` is the same folder as Arcadarr sees it.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path, PurePosixPath

from sqlalchemy import select

from ...db import SessionLocal
from ...models import Platform
from ...words import tr
from ..library_scan import folder_platform_slug
from . import Found, Leftover, Read
from .safe_files import UnsafeFile, read_entries

SOURCE = "ES-DE"
NOT_BROUGHT = {
    "rating": "rating",
    "hidden": "hidden",
    "kidgame": "kid game",
    "completed": "completed",
    "broken": "broken",
    "sortname": "sort name",
    "altemulator": "alternative emulator",
}
FIELDS = {"path", "name", "favorite", "playcount", "lastplayed", *NOT_BROUGHT}
_FALSE = {"", "false", "0", "no"}


def wanted(name: str) -> bool:
    """The files of a zip this importer reads."""
    base = PurePosixPath(name).name.lower()
    return base == "gamelist.xml" or (base.startswith("custom-") and base.endswith(".cfg"))


def _text(el, tag: str) -> str:
    child = el.find(tag)
    return (child.text or "").strip() if child is not None and child.text else ""


def _date(value: str) -> datetime | None:
    """ES-DE writes 20241224T153000, or "not-a-date-time" when never played."""
    for text, fmt in ((value[:15], "%Y%m%dT%H%M%S"), (value[:8], "%Y%m%d")):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _int(value: str) -> int:
    try:
        return max(0, int(float(value)))
    except (ValueError, OverflowError):  # "inf" is an OverflowError
        return 0


class _Paths:
    """ES-DE's paths turned into Arcadarr's."""

    def __init__(self, rom_dir: str | None, their_rom_dir: str | None):
        self.rom_dir = rom_dir.rstrip("/\\") if rom_dir else None
        self.theirs = their_rom_dir.replace("\\", "/").rstrip("/") if their_rom_dir else None

    def _join(self, *parts: str) -> str | None:
        if not self.rom_dir:
            return None
        return os.path.normpath(os.path.join(self.rom_dir, *parts))

    def game(self, system: str, raw: str) -> str | None:
        p = raw.replace("\\", "/")
        if p.startswith("./"):
            return self._join(system, *[x for x in p[2:].split("/") if x])
        if p.startswith("%ROMPATH%"):
            return self._join(*[x for x in p[len("%ROMPATH%") :].split("/") if x])
        if self.theirs and (p == self.theirs or p.startswith(self.theirs + "/")):
            return self._join(*[x for x in p[len(self.theirs) :].split("/") if x])
        if os.path.isabs(raw):
            return os.path.normpath(raw)
        return self._join(system, *[x for x in p.split("/") if x])

    def collection_entry(self, line: str) -> tuple[str, str | None] | None:
        """(system, Arcadarr path) of one collection line."""
        p = line.strip().replace("\\", "/")
        if not p:
            return None
        if p.startswith("%ROMPATH%/"):
            rest = p[len("%ROMPATH%/") :]
        elif self.theirs and p.startswith(self.theirs + "/"):
            rest = p[len(self.theirs) + 1 :]
        else:
            return None
        parts = [x for x in rest.split("/") if x and x != ".."]
        if len(parts) < 2:
            return None
        return parts[0], self._join(*parts)


def _gamelists(root: Path) -> list[tuple[str, Path]]:
    """(system folder, gamelist) pairs, from an unpacked zip or ES-DE's
    folder: ``gamelists/<system>/``, or ``<system>/`` beside the ROMs."""
    found: list[tuple[str, Path]] = []
    seen: set[str] = set()
    candidates = [root / "gamelists", root]
    candidates += [d / "gamelists" for d in _subdirs(root)]
    for base in candidates:
        for d in _subdirs(base):
            gl = d / "gamelist.xml"
            if gl.is_file() and str(gl) not in seen:
                seen.add(str(gl))
                found.append((d.name, gl))
    return found


def _subdirs(path: Path) -> list[Path]:
    try:
        return sorted(p for p in path.iterdir() if p.is_dir() and not p.is_symlink())
    except OSError:
        return []


def _collections(root: Path) -> list[tuple[str, Path]]:
    out = []
    for base in [root / "collections", *[d / "collections" for d in _subdirs(root)]]:
        try:
            files = sorted(base.glob("custom-*.cfg"))
        except OSError:
            continue
        for f in files:
            name = f.stem[len("custom-") :].strip()
            if name:
                out.append((name, f))
    return out


def read(root: Path, *, rom_dir: str | None, their_rom_dir: str | None = None) -> Read:
    """Everything ES-DE has under ``root`` (its folder, or an unpacked zip)."""
    with SessionLocal() as s:
        known = set(s.scalars(select(Platform.slug)))
    paths = _Paths(rom_dir, their_rom_dir)
    games: list[Found] = []
    leftovers: list[Leftover] = []
    by_path: dict[str, Found] = {}
    lists = _gamelists(root)
    if not lists:
        raise UnsafeFile(
            tr("No gamelist.xml files were found. Choose ES-DE's folder (the one with gamelists in it).")
        )
    for system_folder, gl in lists:
        slug = folder_platform_slug(system_folder, known)
        try:
            entries = read_entries(gl, {"game"}, FIELDS)
        except UnsafeFile as e:
            leftovers.append(Leftover("", system_folder, "gamelist", str(gl.name), str(e)))
            continue
        for el in entries:
            raw = _text(el, "path")
            if not raw:
                continue
            title = _text(el, "name") or Path(raw.replace("\\", "/")).stem
            path = paths.game(system_folder, raw)
            f = Found(
                key=f"{system_folder}:{raw}",
                title=title,
                system=slug,
                system_label=system_folder,
                path=path,
                source_path=raw,
                favourite=_text(el, "favorite").lower() == "true",
                play_count=_int(_text(el, "playcount")),
                last_played=_date(_text(el, "lastplayed")),
            )
            for tag, label in NOT_BROUGHT.items():
                value = _text(el, tag)
                if value.lower() not in _FALSE:
                    f.not_brought[label] = value
            games.append(f)
            if path:
                by_path[os.path.normcase(path)] = f
    for name, cfg in _collections(root):
        try:
            lines = cfg.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines[:100_000]:
            entry = paths.collection_entry(line)
            if entry is None:
                if line.strip():
                    leftovers.append(
                        Leftover("", "", f"collection “{name}”", line.strip(), "a path Arcadarr can't place")
                    )
                continue
            system_folder, path = entry
            f = by_path.get(os.path.normcase(path)) if path else None
            if f is None:
                leftovers.append(
                    Leftover(
                        Path(line).stem,
                        system_folder,
                        f"collection “{name}”",
                        line.strip(),
                        "not in a gamelist",
                    )
                )
                continue
            if name not in f.collections:
                f.collections.append(name)
    return Read(source=SOURCE, games=games, leftovers=leftovers)
