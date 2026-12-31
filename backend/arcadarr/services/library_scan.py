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
from ..models import Edition, EditionSource, Game, Platform, VerificationStatus, title_fits
from ..words import tr
from . import game_status, multi_disc
from .dat_catalog import _slug, dats_for, normalize, parse_title
from .lifecycle import busy_work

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
# The scan's write is never left open long: other writes in the app wait for
# it (SQLite holds one writer at a time), and past the database's wait they
# fail. So it also commits after this long, and before hashing a file this
# big while it has anything to save.
COMMIT_SECONDS = 1.0
HASH_ALONE_BYTES = 64 * 1024 * 1024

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
    # Changed in the last STILL_COPYING_SECONDS, or still growing: left for
    # the next scan. Links are never followed or recorded.
    still_copying: int = 0
    links_skipped: int = 0
    games_created: int = 0
    errors: int = 0
    last_error: str | None = None
    skipped_folders: list[str] = field(default_factory=list)
    per_system: dict[str, dict] = field(default_factory=dict)
    started_at: float | None = None
    finished_at: float | None = None


# A file changed in the last 5 minutes is still being copied (disc images
# copy slowly; some tools stop and start). Like Bindarr's folder scan.
STILL_COPYING_SECONDS = 300
# The second look at new files' sizes, once per system folder.
SETTLE_SECONDS = 1.0
# Each folder listing gets this long, in its own thread: a share that hangs
# halfway ends only its own scan (ShareTimeout).
LIST_SECONDS = 30.0

_state = ScanState()
_lock = threading.Lock()
_thread: threading.Thread | None = None


def state() -> dict:
    with _lock:
        return asdict(_state)


def own_folder_names(platforms) -> dict[str, str]:
    """Arcadarr's own system folder names ("Nintendo - Game Boy", the layout
    it files games into) -> slug, so a library it organised scans back in."""
    return {p.folder_name.strip().lower(): p.slug for p in platforms if p.folder_name}


def folder_platform_slug(folder: str, known_slugs: set[str], own: dict[str, str] | None = None) -> str | None:
    name = folder.strip().lower()
    if own and name in own:
        return own[name]
    if name in FOLDER_PLATFORMS:
        return FOLDER_PLATFORMS[name]
    return name if name in known_slugs else None


def plan(
    root: Path, known_slugs: set[str], own: dict[str, str] | None = None
) -> tuple[list[tuple[str, str]], list[str]]:
    """(folder, platform slug) pairs under ``root``, and the folders skipped."""
    pairs: list[tuple[str, str]] = []
    skipped: list[str] = []

    # A system folder may be a link (people link ROM folders into their
    # library, and earlier scans followed them); links inside it are not
    # followed (_walk). The listing has a time limit like every other.
    def is_dir(e: os.DirEntry) -> bool:
        try:
            return e.is_dir()
        except OSError:
            return False

    for d in sorted(Path(e.path) for e in _list(root, root) if not e.name.startswith(".") and is_dir(e)):
        slug = folder_platform_slug(d.name, known_slugs, own)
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
            raise RuntimeError(tr("A library scan is already running."))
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
    except ShareTimeout as e:
        log.warning("Library scan of %s stopped: %s", root, e)
        with _lock:
            _state.errors += 1
            _state.last_error = str(e)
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
                raise RuntimeError(tr("A library scan is already running."))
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


@busy_work("library scan")
def _scan(root: Path, *, systems: list[str] | None, monitor: bool, hash_max_bytes: int) -> None:
    with SessionLocal() as s:
        platforms = {p.slug: p for p in s.scalars(select(Platform)).all()}
        pairs, skipped = plan(root, set(platforms), own_folder_names(platforms.values()))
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
        _remember_count(s, root)
        log.info("Library scan finished: %s", {k: v for k, v in state().items() if isinstance(v, int)})
    # One game per ".m3u" folder and the disc counts, then box art for what
    # the scan added: from ES-DE's media folder if there is one, then from
    # IGDB in the background (nothing without an IGDB key).
    from . import local_media, online_art

    multi_disc.refresh_safely()
    local_media.link_all_safely(root)
    online_art.start(auto=True)


def _remember_count(s, root: Path) -> None:
    """How many ROMs the library folder holds, so an empty folder later
    reads as an unmounted share (services/library_folders.online)."""
    from . import library_folders

    if _stopping():
        return
    f = library_folders.folder_of(root, library_folders.all_folders(s))
    if f is None:
        return
    with _lock:
        seen = _state.files_seen
    if seen:
        f.last_scan_items = seen
        f.empty_confirmed = None
        s.commit()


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
    first_pending = 0.0  # when the first unsaved file of this batch was recorded

    # First the walk: what's new, leaving files still being copied. Then one
    # second look at the sizes for the whole system folder (not one per
    # file): a copy tool that sets an old date from the start still shows a
    # growing size.
    candidates: list[tuple[Path, int]] = []
    for fp, is_link in _walk(folder_path):
        if _stopping():
            return
        ext = fp.suffix.lower()
        if ext not in exts:
            continue
        known = str(fp) in known_paths
        if is_link and not known:
            # A link inside a system folder is never followed for new files;
            # a game already recorded through one keeps it.
            with _lock:
                _state.links_skipped += 1
            continue
        if not known and _still_copying(fp):
            with _lock:
                _state.still_copying += 1
            continue
        with _lock:
            _state.files_seen += 1
            _state.per_system[folder]["files"] += 1
        if known:
            with _lock:
                _state.already_known += 1
            continue
        try:
            candidates.append((fp, fp.stat().st_size))
        except OSError:
            continue
    if candidates and SETTLE_SECONDS:
        time.sleep(SETTLE_SECONDS)
    for fp, size in candidates:
        if _stopping():
            return
        try:
            growing = fp.stat().st_size != size
        except OSError:
            growing = True
        if growing:
            with _lock:
                _state.still_copying += 1
                _state.files_seen -= 1
                _state.per_system[folder]["files"] -= 1
            continue
        if pending and size >= HASH_ALONE_BYTES:
            _finish(s, touched)
            touched = {}
            pending = 0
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
        if not pending:
            first_pending = time.monotonic()
        pending += 1
        if pending >= COMMIT_EVERY or time.monotonic() - first_pending >= COMMIT_SECONDS:
            _finish(s, touched)
            touched = {}
            pending = 0
    _finish(s, touched)


class ShareTimeout(RuntimeError):
    """A folder listing didn't answer within LIST_SECONDS."""


_stuck_lists: dict[str, threading.Thread] = {}
_stuck_lock = threading.Lock()


def _list(path: Path, root: Path) -> list[os.DirEntry]:
    """List one folder in its own thread with a time limit. While a listing
    is stuck for a scan root, that root's scans stop at once rather than pile
    up threads."""
    from concurrent.futures import Future
    from concurrent.futures import TimeoutError as FutureTimeout

    key = os.path.normcase(os.path.abspath(str(root)))
    with _stuck_lock:
        old = _stuck_lists.get(key)
        if old is not None and old.is_alive():
            raise ShareTimeout(_TIMEOUT.format(name=path.name))
    fut: Future = Future()

    def read():
        try:
            with os.scandir(path) as it:
                fut.set_result(list(it))
        except BaseException as e:  # noqa: BLE001
            fut.set_exception(e)

    thread = threading.Thread(target=read, name="library-scan-list", daemon=True)
    thread.start()
    try:
        return fut.result(timeout=LIST_SECONDS)
    except FutureTimeout as e:
        with _stuck_lock:
            _stuck_lists[key] = thread
        raise ShareTimeout(_TIMEOUT.format(name=path.name)) from e


_TIMEOUT = (
    "The folder stopped answering while reading {name}. "
    "Scan again once it's reachable; what was found so far is kept."
)


def _is_link(e: os.DirEntry) -> bool:
    if e.is_symlink():
        return True
    is_junction = getattr(e, "is_junction", None)  # Windows junctions (Python 3.12+)
    return bool(is_junction and is_junction())


def _walk(folder_path: Path):
    """Yield (file path, is_link) under a system folder, sorted, top-down.
    The system folder itself may be a link (a ROM folder linked into the
    library, as before); links inside it are never followed, so there are
    no loops and no wandering into other folders. Raises ShareTimeout."""
    stack = [folder_path]
    while stack:
        d = stack.pop()
        try:
            entries = _list(d, folder_path)
        except ShareTimeout:
            raise
        except OSError as e:
            with _lock:
                _state.errors += 1
                _state.last_error = f"{d.name}: {e}"
            continue
        dirs = []
        for e in sorted(entries, key=lambda x: x.name):
            link = _is_link(e)
            try:
                if not link and e.is_dir(follow_symlinks=False):
                    if not e.name.startswith("."):
                        dirs.append(Path(e.path))
                    continue
                if link:
                    if e.is_file():  # a linked file; a linked folder is never entered
                        yield Path(e.path), True
                    continue
                if e.is_file(follow_symlinks=False):
                    yield Path(e.path), False
            except OSError:
                continue
        stack.extend(reversed(dirs))


def _still_copying(fp: Path) -> bool:
    """True for a file changed in the last STILL_COPYING_SECONDS: it's
    probably still being copied in, so the next scan records it."""
    try:
        return time.time() - fp.stat().st_mtime < STILL_COPYING_SECONDS
    except OSError:
        return True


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

    if result_name is not None and not title_fits(result_name):
        result_name = None  # a dat name too long for a title: the file's own name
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
