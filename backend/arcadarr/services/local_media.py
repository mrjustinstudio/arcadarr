"""Box art, and screenshots to stand in for it, from an ES-DE media folder
next to the library.

A library brought in by the library scan has no metadata-provider ids, so
nothing ever fetched art for it. Collections that ES-DE has scraped keep
their art beside the ROMs, in ES-DE's own layout::

    <media root>/<system folder>/covers/<ROM path inside the system folder, no extension>.png

for example ``downloaded_media/snes/covers/Super Metroid (Japan, USA).png``
for ``ROMs/snes/Super Metroid (Japan, USA).sfc``, and
``downloaded_media/psx/covers/Sub/Game.png`` for ``ROMs/psx/Sub/Game.chd``.
3D boxes are used when a game has no flat cover.

``link_all`` matches every game that has no art yet against those files
and stores the path on ``Game.local_cover_path``; ``/api/games/{id}/cover``
then serves the file. A game that still has none can show its title screen,
or else a screenshot: that path goes on ``Game.screenshot_path`` and is
served by ``/api/games/{id}/screenshot``. It's never box art: the game goes
on counting as one without a cover everywhere, and shows the cover as soon
as it gets one.

Runs at start, after a library scan, with the box art button, and every few
hours (``watch``), so pictures added later are found by themselves. Each
folder is listed once per run. Nothing here writes to the library: the media
folder is read only, and only paths inside it are ever served.

The media root is ``ARCADARR_MEDIA_DIR`` when set, else the first of
``ES-DE/downloaded_media`` or ``downloaded_media`` that exists in the
library folder (or next to the folder a library scan ran on).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
import time
from collections import defaultdict
from pathlib import Path, PurePosixPath

from sqlalchemy import select, update

from .. import runtime_config
from ..config import settings
from ..db import SessionLocal
from ..models import Edition, Game

log = logging.getLogger(__name__)

# Earlier kinds win: a flat cover beats a 3D box.
MEDIA_KINDS = ("covers", "3dboxes")
# What a game without box art shows instead, best first. Not "miximages":
# those are put together from several pictures.
STAND_INS = (("titlescreens",), ("screenshots",))
CHECK_EVERY = 6 * 3600  # seconds
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MEDIA_SUBDIRS = ("ES-DE/downloaded_media", "downloaded_media")
BATCH = 1000
# "(Disc 1)", "(Disc 2 of 3)", "(CD1)", "(Disk A)", "(Side B)"
_DISC_TAG = re.compile(r"\s*\((?:disc|disk|cd|side)\s*[0-9a-d]+(?:\s*of\s*\d+)?\)", re.IGNORECASE)

_lock = threading.Lock()


def _library_bases(scan_root: Path | None = None) -> list[Path]:
    """Folders the media folder may sit in: the library folder, and the
    ROMs folder Settings or a scan names, with the folder above it."""
    bases: list[Path] = []
    if settings.library_dir:
        bases.append(Path(settings.library_dir))
    roots = [scan_root] if scan_root is not None else []
    try:
        recorded = runtime_config.get_with_fallback("library.root", None)
    except Exception:  # no database yet
        recorded = None
    if recorded:
        roots.append(Path(str(recorded)))
    for r in roots:
        bases += [r, r.parent]
    return list(dict.fromkeys(bases))


def media_root(scan_root: Path | None = None) -> Path | None:
    """The ES-DE media folder to read, or None when there isn't one."""
    configured = getattr(settings, "media_dir", None)
    if configured:
        p = Path(configured)
        return p if p.is_dir() else None
    for base in _library_bases(scan_root):
        for sub in MEDIA_SUBDIRS:
            p = base / sub
            if p.is_dir():
                return p
    return None


class MediaIndex:
    """The image files of one media root, listed once per system folder."""

    def __init__(self, root: Path):
        self.root = root
        self._systems: set[str] | None = None
        self._by_system: dict[tuple[str, tuple], tuple[dict[str, Path], dict[str, Path]]] = {}
        # Systems with a folder that couldn't be listed: "no picture" says
        # nothing there.
        self.unread: set[str] = set()

    def systems(self) -> set[str]:
        if self._systems is None:
            try:
                self._systems = {d.name for d in self.root.iterdir() if d.is_dir()}
            except OSError:
                self._systems = set()
        return self._systems

    def _index(self, system: str, kinds: tuple[str, ...]) -> tuple[dict[str, Path], dict[str, Path]]:
        if (system, kinds) not in self._by_system:
            exact: dict[str, Path] = {}
            folded: dict[str, Path] = {}

            def failed(e: OSError) -> None:
                if not isinstance(e, FileNotFoundError):  # most systems lack some kind
                    self.unread.add(system)
                    log.warning("Box art: couldn't list %s: %s", e.filename, e.strerror)

            # Later kinds first, so the preferred kind overwrites them.
            for kind in reversed(kinds):
                base = self.root / system / kind
                for dirpath, _dirs, files in os.walk(base, onerror=failed):
                    rel_dir = PurePosixPath(Path(dirpath).relative_to(base).as_posix())
                    for name in files:
                        stem, ext = os.path.splitext(name)
                        if ext.lower() not in IMAGE_EXTS:
                            continue
                        key = (rel_dir / stem).as_posix().removeprefix("./")
                        exact[key] = Path(dirpath, name)
                        folded[key.casefold()] = Path(dirpath, name)
            self._by_system[system, kinds] = (exact, folded)
        return self._by_system[system, kinds]

    def system_of(self, rom_path: str) -> str | None:
        """The system folder a ROM file is in, if the media folder has it."""
        parts = PurePosixPath(rom_path.replace("\\", "/")).parts
        return next((p for p in parts[:-1] if p in self.systems()), None)

    def find(self, rom_path: str, kinds: tuple[str, ...] = MEDIA_KINDS) -> Path | None:
        """The image for one ROM file, by ES-DE's naming, or None.

        A disc of a multi-disc game usually has no image of its own: ES-DE
        shows the game's .m3u, which sits in the system folder and is named
        like the disc without "(Disc 1)". A folder ES-DE treats as one game
        ("Game.m3u/Game_Disk1.adf") has its image under the folder's name.
        So a miss tries those names too.
        """
        parts = PurePosixPath(rom_path.replace("\\", "/")).parts
        systems = self.systems()
        for i, part in enumerate(parts[:-1]):
            if part not in systems:
                continue
            rest = parts[i + 1 :]
            stem = os.path.splitext(rest[-1])[0]
            whole = _DISC_TAG.sub("", stem).strip()
            keys = [
                PurePosixPath(*rest[:-1], stem).as_posix(),
                PurePosixPath(*rest[:-1], whole).as_posix(),
            ]
            # The folders the file is in, deepest first, by their own name.
            for j in range(len(rest) - 2, -1, -1):
                keys.append(PurePosixPath(*rest[:j], os.path.splitext(rest[j])[0]).as_posix())
            keys += [whole, stem]
            exact, folded = self._index(part, kinds)
            for key in dict.fromkeys(keys):
                hit = exact.get(key) or folded.get(key.casefold())
                if hit is not None:
                    return hit
        return None

    def first(self, files: list[str], kinds: tuple[str, ...] = MEDIA_KINDS) -> Path | None:
        """The image for a game: that of the first of its files to have one."""
        return next((hit for f in files if (hit := self.find(f, kinds))), None)


_allowed: tuple[tuple, float, list[Path]] | None = None


def _allowed_roots() -> list[Path]:
    """The folders covers may be served from, worked out at most once a
    minute: a page of game cards asks for dozens of covers at once, and
    each lookup reads Settings."""
    global _allowed
    now = time.monotonic()
    configured = getattr(settings, "media_dir", None)
    key = (configured, settings.library_dir, settings.data_dir)
    if _allowed is None or _allowed[0] != key or now - _allowed[1] > 60:
        bases = [Path(configured)] if configured else _library_bases()
        _allowed = (key, now, [b.resolve() for b in bases])
    return _allowed[2]


def safe_cover(path: str | None) -> Path | None:
    """``path`` if it is an image inside the media folder (or, when none is
    set, the library folders) and still there; None otherwise. Guards the
    cover route."""
    if not path:
        return None
    p = Path(path)
    if p.suffix.lower() not in IMAGE_EXTS:
        return None
    try:
        resolved = p.resolve()
        if not any(resolved.is_relative_to(r) for r in _allowed_roots()):
            return None
        return resolved if resolved.is_file() else None
    except OSError:
        return None


def safe_screenshot(path: str | None) -> Path | None:
    """``path`` if it is an image inside the ES-DE media folder itself and
    still there; None otherwise. Guards the screenshot route."""
    shot = safe_cover(path)
    if shot is None or getattr(settings, "media_dir", None):
        return shot  # with media_dir set, safe_cover allows that folder only
    inside = (shot.relative_to(r).parts for r in _allowed_roots() if shot.is_relative_to(r))
    return shot if any("downloaded_media" in parts[:-1] for parts in inside) else None


def _stand_in(index: MediaIndex, files: list[str], now: str | None) -> str | None:
    """The title screen or screenshot for a game without box art. ``now`` is
    the one it has: kept when a folder it could be in couldn't be read."""
    hit = next((h for kinds in STAND_INS if (h := index.first(files, kinds))), None)
    if now and any(index.system_of(f) in index.unread or index.system_of(f) is None for f in files):
        return now
    return str(hit) if hit else None


def link_all(scan_root: Path | None = None) -> dict:
    """Give every game without art its ES-DE image, if one exists, or a
    screenshot to show until there is one. Returns ``{"media_root", "games",
    "linked", "screenshots", "seconds"}``; ``screenshots`` is how many games
    without a cover show one now."""
    started = time.monotonic()
    root = media_root(scan_root)
    out = {
        "media_root": str(root) if root else None,
        "games": 0,
        "linked": 0,
        "screenshots": 0,
        "seconds": 0.0,
    }
    if root is None:
        return out
    # One at a time; a second caller (a scan finishing during the startup
    # pass) waits, then finds only what is still missing.
    if not _lock.acquire(timeout=600):
        out["busy"] = True
        return out
    try:
        index = MediaIndex(root)
        with SessionLocal() as s:
            rows = s.execute(
                select(Edition.game_id, Edition.file_path, Game.screenshot_path)
                .join(Game, Game.id == Edition.game_id)
                .where(Game.local_cover_path.is_(None))
                .where(Game.cover_url.is_(None))
            ).all()
            paths: dict[int, list[str]] = defaultdict(list)
            shots: dict[int, str | None] = {}
            for game_id, file_path, shot in rows:
                paths[game_id].append(file_path)
                shots[game_id] = shot
            s.rollback()  # reading the folders can take a while: hold nothing
            out["games"] = len(paths)
            found: list[dict] = []
            changed: list[dict] = []
            for game_id, files in paths.items():
                files.sort()
                cover = index.first(files)
                if cover is not None:
                    found.append({"id": game_id, "local_cover_path": str(cover)})
                    continue
                shot = _stand_in(index, files, shots[game_id])
                if shot != shots[game_id]:
                    changed.append({"id": game_id, "screenshot_path": shot})
                out["screenshots"] += bool(shot)
            for some in (found, changed):
                for i in range(0, len(some), BATCH):
                    s.execute(update(Game), some[i : i + BATCH])
                    s.commit()
            out["linked"] = len(found)
    finally:
        _lock.release()
    out["seconds"] = round(time.monotonic() - started, 1)
    log.info(
        "Box art: linked %d of %d games without art to ES-DE images in %s; "
        "%d without box art show a screenshot (%.1f s)",
        out["linked"],
        out["games"],
        root,
        out["screenshots"],
        out["seconds"],
    )
    return out


def link_all_safely(scan_root: Path | None = None) -> dict | None:
    try:
        return link_all(scan_root)
    except Exception:  # logged; a startup or scan must not fail over art
        log.exception("Box art: linking ES-DE images failed")
        return None


async def watch() -> None:
    """Look for new pictures every few hours. The first look is the one at
    start (``main._box_art_on_start``)."""
    while True:
        await asyncio.sleep(CHECK_EVERY)
        await asyncio.to_thread(link_all_safely)
