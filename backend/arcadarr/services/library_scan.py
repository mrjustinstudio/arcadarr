"""Library scan: bring ROMs already on disk into Arcadarr where they are.

The import pipeline files a ROM into Arcadarr's own layout (hardlink or
copy) and only for a game the library already knows. A collection that
already exists - an EmulationStation / ES-DE ``roms`` folder, say - needs
the opposite: record every file where it lies, never write to the
library, and create the games from what the files are.

For each system folder (``gb``, ``psx``, ``segacd``... see
``FOLDER_PLATFORMS``; Arcadarr's own folder names work too) every file
with one of the system's ROM extensions becomes an Edition of a Game:

1. Hash it (unless it is a container format whose hash no dat lists, or
   bigger than ``hash_max_bytes``) and look the hash up in that system's
   No-Intro / Redump dats. A hit names the game and marks it verified.
2. Otherwise match the file name against the game names in those dats
   ("Final Fantasy VII (USA) (Disc 1).chd" -> "Final Fantasy VII").
3. Otherwise take the title from the file name itself.

Discs and regional versions of one title share a Game. A folder named
"<Game>.m3u" is one game, as ES-DE shows it: every file in it belongs to
the game named after the folder (services.multi_disc). Files already
recorded are skipped, so a scan can be re-run to pick up new files.
Games are added unmonitored unless asked otherwise, so nothing gets
searched or "upgraded" just because a scan found it.

One scan runs at a time, in a background thread; ``state()`` reports
its progress for the UI.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from sqlalchemy import select

from .. import verification
from ..db import SessionLocal
from ..models import Edition, EditionSource, Game, Platform, VerificationStatus
from . import game_status, multi_disc
from .dat_catalog import _slug, dats_for, normalize, parse_title

log = logging.getLogger(__name__)

# ES-DE / EmulationStation / Batocera / RetroPie folder names -> Arcadarr
# platform slugs. Arcadarr's own slugs are accepted as folder names too.
# Arcade folders (mame, fbneo, cps1-3) are left out on purpose: their
# files are MAME short names ("sf2.zip"), which need a MAME list to name.
FOLDER_PLATFORMS: dict[str, str] = {
    "nes": "nes",
    "famicom": "nes",
    "fds": "famicom_fds",
    "snes": "snes",
    "sfc": "snes",
    "n64": "n64",
    "gb": "gb",
    "gbc": "gbc",
    "gba": "gba",
    "nds": "nds",
    "n3ds": "3ds",
    "n3ds-encrypted": "3ds",
    "sega32x": "32x",
    "32x": "32x",
    "3ds": "3ds",
    "gc": "gamecube",
    "gamecube": "gamecube",
    "wii": "wii",
    "virtualboy": "vboy",
    "psx": "ps1",
    "ps1": "ps1",
    "ps2": "ps2",
    "psp": "psp",
    "psp-minis": "psp",
    "genesis": "md",
    "megadrive": "md",
    "mastersystem": "sms",
    "gamegear": "gg",
    "sg-1000": "sg1000",
    "segacd": "megacd",
    "megacd": "megacd",
    "saturn": "saturn",
    "dreamcast": "dreamcast",
    "atari2600": "a2600",
    "atari5200": "a5200",
    "atari7800": "a7800",
    "atarilynx": "lynx",
    "lynx": "lynx",
    "atarijaguar": "jaguar",
    "jaguar": "jaguar",
    "pcengine": "pcengine",
    "tg16": "pcengine",
    "pcenginecd": "pcecd",
    "tg-cd": "pcecd",
    "pcfx": "pcfx",
    "neogeo": "neogeo",
    "neogeocd": "neogeocd",
    "ngp": "ngp",
    "ngpc": "ngpc",
    "wonderswan": "ws",
    "wonderswancolor": "wsc",
    "colecovision": "coleco",
    "intellivision": "intellivision",
    "odyssey2": "odyssey2",
    "c64": "c64",
    "amiga": "amiga",
    "zxspectrum": "zx",
    "msx": "msx",
    "msx1": "msx",
    "apple2": "appleii",
    "dos": "dos",
    "pc": "dos",
    "3do": "3do",
}

# Formats whose own hash is never what a dat lists (compressed or
# re-packed images, playlists): matched by name only.
NAME_ONLY_EXTENSIONS = {".chd", ".rvz", ".wbfs", ".cso", ".pbp", ".zip", ".7z", ".cia"}
# Archives are accepted for any system (matched by name), since many
# collections keep cartridge ROMs zipped.
ARCHIVE_EXTENSIONS = {".zip", ".7z"}

DEFAULT_HASH_MAX_BYTES = 1024 * 1024 * 1024  # 1 GB
COMMIT_EVERY = 500

_REVISION = re.compile(r"\((Rev [A-Z0-9.]+|v[\d.]+)\)", re.IGNORECASE)
# "Game_Disk1", "Game - Disk 2", "Game Side A": several files, one game.
_DISK_SUFFIX = re.compile(
    r"(?:^|[\s_\-]+)(?:disk|disc|side)[\s_]*(?:\d+|[a-d])(?:[\s_]*of[\s_]*\d+)?$", re.IGNORECASE
)

# Arcade sets are named by MAME short name (sf2.zip, mslug.zip). With no
# MAME list to turn those into titles they would become games called
# "sf2", so these systems are left out of the scan.
SHORT_NAME_PLATFORMS = {
    "arcade",
    "mame",
    "neogeo",
    "fbneo",
    "cps1",
    "cps2",
    "cps3",
    "daphne",
    "naomi",
    "atomiswave",
}


@dataclass
class ScanState:
    running: bool = False
    stopping: bool = False
    root: str | None = None
    systems: list[str] = field(default_factory=list)
    system: str | None = None
    files_seen: int = 0
    added: int = 0
    verified: int = 0
    by_name: int = 0
    by_file_name: int = 0
    already_known: int = 0
    games_created: int = 0
    errors: int = 0
    last_error: str | None = None
    skipped_folders: list[str] = field(default_factory=list)
    per_system: dict[str, dict] = field(default_factory=dict)
    started_at: float | None = None
    finished_at: float | None = None


_state = ScanState()
_lock = threading.Lock()
_thread: threading.Thread | None = None


def state() -> dict:
    with _lock:
        return asdict(_state)


def folder_platform_slug(folder: str, known_slugs: set[str]) -> str | None:
    name = folder.strip().lower()
    if name in FOLDER_PLATFORMS:
        return FOLDER_PLATFORMS[name]
    return name if name in known_slugs else None


def plan(root: Path, known_slugs: set[str]) -> tuple[list[tuple[str, str]], list[str]]:
    """(folder, platform slug) pairs under ``root``, and the folders skipped."""
    pairs: list[tuple[str, str]] = []
    skipped: list[str] = []
    for d in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        slug = folder_platform_slug(d.name, known_slugs)
        if slug is None or slug in SHORT_NAME_PLATFORMS:
            skipped.append(d.name)
        else:
            pairs.append((d.name, slug))
    return pairs, skipped


def start(root: Path, *, systems: list[str] | None, monitor: bool, hash_max_bytes: int) -> dict:
    """Start a scan in the background. Raises RuntimeError if one is running."""
    global _thread, _state
    with _lock:
        if _state.running:
            raise RuntimeError("A library scan is already running.")
        _state = ScanState(running=True, root=str(root), started_at=time.time())
    _thread = threading.Thread(
        target=_run_safely,
        args=(root,),
        kwargs={"systems": systems, "monitor": monitor, "hash_max_bytes": hash_max_bytes},
        name="library-scan",
        daemon=True,
    )
    _thread.start()
    return state()


def stop() -> dict:
    with _lock:
        if _state.running:
            _state.stopping = True
    return state()


def wait(timeout: float | None = None) -> None:
    """Block until the current scan ends (tests, CLI)."""
    if _thread is not None:
        _thread.join(timeout)


def _run_safely(root: Path, **kw) -> None:
    try:
        run(root, _reset=False, **kw)
    except Exception as e:  # pragma: no cover - logged and surfaced in state
        log.exception("Library scan failed")
        with _lock:
            _state.errors += 1
            _state.last_error = str(e)
    finally:
        with _lock:
            _state.running = False
            _state.stopping = False
            _state.system = None
            _state.finished_at = time.time()


def run(
    root: Path,
    *,
    systems: list[str] | None = None,
    monitor: bool = False,
    hash_max_bytes: int = DEFAULT_HASH_MAX_BYTES,
    _reset: bool = True,
) -> dict:
    """Scan ``root`` synchronously. ``systems`` limits it to those folder
    names or platform slugs. Returns the final state."""
    global _state
    if _reset:
        with _lock:
            if _state.running:
                raise RuntimeError("A library scan is already running.")
            _state = ScanState(running=True, root=str(root), started_at=time.time())
    try:
        _scan(root, systems=systems, monitor=monitor, hash_max_bytes=hash_max_bytes)
    finally:
        if _reset:
            with _lock:
                _state.running = False
                _state.system = None
                _state.finished_at = time.time()
    return state()


def _scan(root: Path, *, systems: list[str] | None, monitor: bool, hash_max_bytes: int) -> None:
    with SessionLocal() as s:
        platforms = {p.slug: p for p in s.scalars(select(Platform)).all()}
        pairs, skipped = plan(root, set(platforms))
        if systems:
            wanted = {x.strip().lower() for x in systems}
            pairs = [(f, slug) for f, slug in pairs if f.lower() in wanted or slug in wanted]
        known_paths = set(s.scalars(select(Edition.file_path)).all())
        with _lock:
            _state.systems = [f for f, _ in pairs]
            _state.skipped_folders = skipped
        log.info("Library scan of %s: %d system folders, %d skipped", root, len(pairs), len(skipped))

        for folder, slug in pairs:
            if _stopping():
                break
            platform = platforms.get(slug)
            if platform is None:
                with _lock:
                    _state.skipped_folders.append(folder)
                continue
            with _lock:
                _state.system = folder
                _state.per_system[folder] = {"platform": slug, "files": 0, "added": 0, "verified": 0}
            _scan_system(s, root / folder, folder, platform, known_paths, monitor, hash_max_bytes)
            s.commit()
        log.info("Library scan finished: %s", {k: v for k, v in state().items() if isinstance(v, int)})
    # One game per ".m3u" folder and the disc counts, then box art for what
    # the scan added: from ES-DE's media folder if there is one, then from
    # IGDB in the background (nothing without an IGDB key).
    from . import local_media, online_art

    multi_disc.refresh_safely()
    local_media.link_all_safely(root)
    online_art.start(auto=True)


def _stopping() -> bool:
    with _lock:
        return _state.stopping


def _scan_system(
    s, folder_path: Path, folder: str, platform: Platform, known_paths: set[str], monitor: bool, hash_max: int
) -> None:
    exts = {e.lower() for e in (platform.rom_extensions or [])} | ARCHIVE_EXTENSIONS
    indexes = dats_for(platform)
    by_name: dict[str, str] = {}
    for idx in indexes:
        for entry in list(idx.by_sha1.values()) + list(idx.by_crc32.values()):
            by_name.setdefault(entry.title.strip().lower(), entry.title)
    games: dict[str, Game] = {}
    for g in s.scalars(select(Game).where(Game.platform_id == platform.id)).all():
        games.setdefault(normalize(g.title), g)
    touched: dict[int, Game] = {}
    pending = 0

    for dirpath, dirnames, filenames in os.walk(folder_path):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fname in sorted(filenames):
            if _stopping():
                return
            fp = Path(dirpath) / fname
            ext = fp.suffix.lower()
            if ext not in exts:
                continue
            with _lock:
                _state.files_seen += 1
                _state.per_system[folder]["files"] += 1
            if str(fp) in known_paths:
                with _lock:
                    _state.already_known += 1
                continue
            try:
                edition, game, how = _record(s, fp, platform, indexes, by_name, games, monitor, hash_max)
            except OSError as e:
                with _lock:
                    _state.errors += 1
                    _state.last_error = f"{fp.name}: {e}"
                continue
            known_paths.add(str(fp))
            touched[game.id] = game
            with _lock:
                _state.added += 1
                _state.per_system[folder]["added"] += 1
                if how == "hash":
                    _state.verified += 1
                    _state.per_system[folder]["verified"] += 1
                elif how == "dat_name":
                    _state.by_name += 1
                else:
                    _state.by_file_name += 1
            pending += 1
            if pending >= COMMIT_EVERY:
                _finish(s, touched)
                touched = {}
                pending = 0
    _finish(s, touched)


def _finish(s, touched: dict[int, Game]) -> None:
    for g in touched.values():
        game_status.recompute(g, session=s)
    s.commit()


def _record(s, fp, platform, indexes, by_name, games, monitor, hash_max):
    size = fp.stat().st_size
    ext = fp.suffix.lower()
    stem = fp.stem
    result = None
    how = "file_name"
    if indexes and ext not in NAME_ONLY_EXTENSIONS and size <= hash_max:
        result = verification.verify_rom(fp, indexes=indexes)
        if result.matched_title is None:
            result_name = None
        else:
            result_name = result.matched_title
            how = "hash"
    else:
        result_name = None

    if result_name is None and stem.strip().lower() in by_name:
        result_name = by_name[stem.strip().lower()]
        how = "dat_name"

    info = parse_title(result_name or stem)
    title = _DISK_SUFFIX.sub("", info.base).strip(" _-") or info.base
    folder = multi_disc.folder_of(str(fp))
    if folder is not None:
        # A disc in an ES-DE ".m3u" folder: the game is the folder.
        title = multi_disc.folder_title(folder[1])
    key = normalize(title) or normalize(stem) or stem.lower()
    game = games.get(key)
    if game is None:
        game = Game(title=title, slug=_slug(title), platform_id=platform.id, monitored=monitor)
        s.add(game)
        s.flush()
        games[key] = game
        with _lock:
            _state.games_created += 1

    if how == "hash":
        status = result.status
    else:
        status = VerificationStatus.UNVERIFIED
    rev = _REVISION.search(result_name or stem)
    edition = Edition(
        game_id=game.id,
        file_path=str(fp),
        file_size=size,
        region=info.regions[0] if info.regions else "Unknown",
        revision=rev.group(1) if rev else None,
        verification_status=status,
        verification_hash=result.sha1 if result is not None else None,
        source=EditionSource.MANUAL,
    )
    s.add(edition)
    return edition, game, how
