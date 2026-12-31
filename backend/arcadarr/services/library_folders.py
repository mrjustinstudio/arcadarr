"""Several library folders (Radarr's root folders).

Folder 1 is the install's own library folder. Its path is None in the
database and follows ARCADARR_LIBRARY_DIR (or the folder the setup wizard
saved), as before, so an install that never adds a folder works exactly as
it always has.

Where a new file goes, first match wins (``target_for``): the game's own
choice, its system's choice, the default folder (setting
``library_folder_default``), then folder 1. A read-only or unknown choice is
skipped. Changing a choice never moves files that are already there.

An edition's folder comes from its file path (``folder_of``): the folder
with the longest path the file sits under. A relative path is inside
folder 1. No edition row records it.

A folder is offline when its path can't be listed in ``PROBE_SECONDS``, or
is empty although it's known to hold ROMs (an unmounted share often shows as
an empty folder). While a folder is offline its games are not missing: the
audit leaves them alone, no download starts for them, and imports aimed at
it wait (``OfflineFolder``).
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
import time
from concurrent.futures import Future, wait
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, object_session

from .. import runtime_config, typed_path
from ..config import settings
from ..models import Edition, Game, LibraryFolder, Platform
from ..words import tr

log = logging.getLogger(__name__)

DEFAULT_KEY = "library_folder_default"
MAIN_ID = 1


class OfflineFolder(RuntimeError):
    """The folder a file should go to can't be reached right now."""


class FolderError(ValueError):
    """A folder choice or change that can't be made; the message says why."""


def path_of(folder: LibraryFolder) -> Path | None:
    """The folder's path. Folder 1 follows the configured library folder,
    which may not be set yet (None)."""
    if folder.path:
        return Path(folder.path)
    return Path(settings.library_dir) if settings.library_dir else None


def ensure_main(session: Session) -> LibraryFolder:
    """Folder 1, made if it isn't there (migration 2 and init_db make it, so
    this is a safety net).

    It's made in a short transaction of its own, not the caller's: a page
    that only reads would otherwise hold an unsaved row, and a second
    request making the same row would clash with it or, on Postgres, wait
    for it for as long as the first stays open."""
    main = session.get(LibraryFolder, MAIN_ID)
    if main is None:
        make_main(session.get_bind())
        main = session.get(LibraryFolder, MAIN_ID)
    return main


def make_main(bind) -> None:
    """Add folder 1 if it's missing, in its own transaction. Two at once
    don't clash (ON CONFLICT DO NOTHING)."""
    from ..upsert import insert

    engine = getattr(bind, "engine", bind)
    with engine.begin() as conn:
        stmt = insert(conn, LibraryFolder).values(id=MAIN_ID, name="Main", path=None, read_only=False)
        conn.execute(stmt.on_conflict_do_nothing(index_elements=["id"]))
        if conn.dialect.name == "postgresql":
            # Its own id doesn't move Postgres's counter: move it past, or the
            # next folder added would be given id 1 again.
            from sqlalchemy import text

            conn.execute(
                text(
                    "SELECT setval(pg_get_serial_sequence('library_folders', 'id'), "
                    "(SELECT MAX(id) FROM library_folders))"
                )
            )


def all_folders(session: Session) -> list[LibraryFolder]:
    ensure_main(session)
    return list(session.scalars(select(LibraryFolder).order_by(LibraryFolder.id)))


def roots(session: Session) -> list[Path]:
    """Every folder's path that is set, for "is this file in the library"."""
    return [p for p in (path_of(f) for f in all_folders(session)) if p is not None]


def holds_a_library_folder(path: Path | str) -> bool:
    """``path`` is a library folder or holds one: never removed as a whole."""
    from ..db import SessionLocal

    p = Path(path).resolve()
    with SessionLocal() as s:
        found = roots(s)
    if settings.library_dir is not None:
        found.append(Path(settings.library_dir))
    for root in found:
        r = Path(root).resolve()
        if r == p or p in r.parents:
            return True
    return False


def _norm(path: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def folder_of(path: str | Path | None, folders: list[LibraryFolder]) -> LibraryFolder | None:
    """The folder ``path`` sits in (the deepest one). A relative path is a
    path inside folder 1."""
    if not path:
        return None
    if not Path(path).is_absolute():
        return next((f for f in folders if f.id == MAIN_ID), None)
    p = _norm(path)
    best: tuple[int, LibraryFolder] | None = None
    for f in folders:
        root = path_of(f)
        if root is None:
            continue
        r = _norm(root)
        if _under(p, r) and (best is None or len(r) > best[0]):
            best = (len(r), f)
    return best[1] if best else None


def has_files(session: Session, folder: LibraryFolder) -> bool:
    """True when this folder is known to hold ROMs: a scan found some, or an
    edition's file is recorded under it."""
    if folder.last_scan_items:
        return True
    root = path_of(folder)
    if root is None:
        return False
    r = str(root).rstrip("/\\")
    hit = session.scalar(
        select(Edition.id)
        .where(
            (Edition.file_path == r)
            | Edition.file_path.startswith(r + "/", autoescape=True)
            | Edition.file_path.startswith(r + "\\", autoescape=True)
        )
        .limit(1)
    )
    if hit is None and folder.id == MAIN_ID:
        # Folder 1 also holds editions recorded with a relative path.
        hit = session.scalar(
            select(Edition.id)
            .where(~Edition.file_path.startswith("/"), ~Edition.file_path.contains(":"))
            .limit(1)
        )
    return hit is not None


# A share whose server is off can make a plain stat or listing hang for a
# long time (a hard CIFS/NFS mount). Probes run in their own threads with a
# short wait, so no caller (the queue watcher, the Status page) ever blocks
# on one; a probe that doesn't answer in time counts as offline, and while it
# is still stuck no second one is started for the same path.
PROBE_SECONDS = 3.0
PROBE_FRESH = 10.0
# A NAS drive that's asleep can take 10 s or more to wake, so one slow
# answer isn't "offline": a folder is "checking" (no downloads, nothing
# marked missing, no warning) until listings have failed or hung for this
# long without a good answer in between.
OFFLINE_AFTER = 30.0
_trouble_since: dict[str, float] = {}
_stuck: dict[str, Future] = {}
_stuck_lock = threading.Lock()
_recent: dict[str, tuple[float, object]] = {}


def _submit(root: Path, fn) -> tuple[str, Future | None]:
    key = f"{fn.__name__}:{_norm(root)}"
    with _stuck_lock:
        fut = _stuck.get(key)
        if fut is not None and not fut.done():
            return key, None  # still stuck from before: don't pile up
        fut = Future()
        _stuck[key] = fut

    def run():
        try:
            value = fn(root)
        except BaseException as e:  # noqa: BLE001
            fut.set_exception(e)
            return
        # A slow answer (a drive waking up) still counts once it comes.
        _recent[key] = (time.monotonic(), value)
        fut.set_result(value)

    threading.Thread(target=run, name="folder-probe", daemon=True).start()
    return key, fut


def _probe(root: Path, fn, default):
    key = f"{fn.__name__}:{_norm(root)}"
    hit = _recent.get(key)
    if hit is not None and time.monotonic() - hit[0] < PROBE_FRESH:
        return hit[1]
    key, fut = _submit(root, fn)
    if fut is None:
        return default
    try:
        value = fut.result(timeout=PROBE_SECONDS)
    except FutureTimeout:
        log.warning("Library folder %s doesn't answer; treating it as offline", root)
        return default
    except Exception:  # noqa: BLE001
        return default
    _recent[key] = (time.monotonic(), value)
    return value


def forget_probes() -> None:
    """Drop remembered answers (tests, and after a folder is changed)."""
    _recent.clear()
    _trouble_since.clear()


def warm(folders: list[LibraryFolder]) -> None:
    """Probe every folder at once, waiting PROBE_SECONDS in all (not per
    folder), so a page listing several folders never waits on them one by
    one."""
    started = []
    for f in folders:
        root = path_of(f)
        if root is None:
            continue
        for fn in (_lists_something, _usage):
            key, fut = _submit(root, fn)
            if fut is not None:
                started.append((key, fut))
    if not started:
        return
    wait([fut for _, fut in started], timeout=PROBE_SECONDS)
    now = time.monotonic()
    for key, fut in started:
        if fut.done() and fut.exception() is None:
            _recent[key] = (now, fut.result())


def _lists_something(root: Path) -> bool | None:
    """True: has entries. False: empty. None: can't be listed."""
    try:
        with os.scandir(root) as it:
            return next(it, None) is not None
    except OSError:
        return None


def _writable(root: Path) -> bool:
    """Can Arcadarr write here? False for a read-only mount (Docker ``:ro``)
    or a folder whose permissions don't let it."""
    return os.access(root, os.W_OK)


def writable(folder: LibraryFolder) -> bool | None:
    """True / False, or None when the folder can't be asked right now."""
    root = path_of(folder)
    if root is None:
        return None
    return _probe(root, _writable, None)


def _usage(root: Path):
    try:
        u = shutil.disk_usage(root)
    except OSError:
        return None, None
    return u.free, u.total


def offline_reason(folder: LibraryFolder, session: Session | None = None) -> str | None:
    """None when online; otherwise why not:

    - "checking": a listing failed or was slow, for less than
      OFFLINE_AFTER (a drive waking up); treated as offline for downloads
      and the audit, but not warned about;
    - "unreachable": the folder can't be listed or isn't there, for
      OFFLINE_AFTER;
    - "hung": it hasn't answered in time, for OFFLINE_AFTER;
    - "empty": it lists nothing, though it's known to hold ROMs (an
      unmounted share), unless the admin said it really is empty.

    A folder with nothing in it yet counts as online, and so does folder 1
    with no path set (there's nothing to reach)."""
    root = path_of(folder)
    if root is None:
        return None
    seen = _probe(root, _lists_something, "hung")
    key = _norm(root)
    if seen is True:
        _trouble_since.pop(key, None)
        return None
    if seen == "hung" or seen is None:
        since = _trouble_since.setdefault(key, time.monotonic())
        if time.monotonic() - since < OFFLINE_AFTER:
            return "checking"
        return "hung" if seen == "hung" else "unreachable"
    _trouble_since.pop(key, None)
    if folder.empty_confirmed:
        return None
    known = folder.last_scan_items if session is None else has_files(session, folder)
    return "empty" if known else None


def online(folder: LibraryFolder, session: Session | None = None) -> bool:
    return offline_reason(folder, session) is None


def known_items(session: Session, folder: LibraryFolder) -> int:
    """How many ROMs this folder is known to hold: the last scan's count, or
    the editions recorded under it, whichever is more."""
    root = path_of(folder)
    count = 0
    if root is not None:
        r = str(root).rstrip("/\\")
        count = (
            session.scalar(
                select(func.count(Edition.id)).where(
                    (Edition.file_path == r)
                    | Edition.file_path.startswith(r + "/", autoescape=True)
                    | Edition.file_path.startswith(r + "\\", autoescape=True)
                )
            )
            or 0
        )
    return max(count, folder.last_scan_items or 0)


def space(folder: LibraryFolder) -> tuple[int | None, int | None]:
    """(free, total) bytes, or (None, None) when the folder can't be read."""
    root = path_of(folder)
    if root is None:
        return None, None
    return _probe(root, _usage, (None, None))


@dataclass
class FolderState:
    """Which folders are offline, worked out once per sweep."""

    folders: list[LibraryFolder]
    offline_ids: set[int]  # offline or still being checked
    checking_ids: set[int] = field(default_factory=set)

    def offline_path(self, path: str | Path | None) -> bool:
        f = folder_of(path, self.folders)
        return f is not None and f.id in self.offline_ids

    def read_only_path(self, path: str | Path | None) -> bool:
        f = folder_of(path, self.folders)
        return f is not None and f.read_only

    def offline(self) -> list[LibraryFolder]:
        return [f for f in self.folders if f.id in self.offline_ids]


def state(session: Session) -> FolderState:
    folders = all_folders(session)
    warm(folders)
    reasons = {f.id: offline_reason(f, session) for f in folders}
    return FolderState(
        folders,
        {fid for fid, r in reasons.items() if r is not None},
        {fid for fid, r in reasons.items() if r == "checking"},
    )


# ---- where new files go ----------------------------------------------------


def default_id() -> int | None:
    raw = runtime_config.get_with_fallback(DEFAULT_KEY, None)
    try:
        return int(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _usable(session: Session, folder_id: int | None) -> LibraryFolder | None:
    if not folder_id:
        return None
    f = session.get(LibraryFolder, folder_id)
    if f is None or f.read_only or writable(f) is False:
        return None
    return f


def target_for(session: Session, game: Game) -> LibraryFolder:
    platform = game.platform if game.platform_id else None
    for choice in (
        game.library_folder_id,
        platform.library_folder_id if platform is not None else None,
        default_id(),
    ):
        f = _usable(session, choice)
        if f is not None:
            return f
    return ensure_main(session)


def target_dir(game: Game) -> Path | None:
    """The library folder a new file of this game goes into. Without a
    session (a game that isn't saved) that's folder 1."""
    session = object_session(game)
    if session is None:
        return Path(settings.library_dir) if settings.library_dir else None
    return path_of(target_for(session, game))


def check_choice(session: Session, folder_id: int | None) -> None:
    """For a game's or system's choice: None clears it; anything else must
    be a folder that exists and can be written to."""
    if folder_id is None:
        return
    f = session.get(LibraryFolder, folder_id)
    if f is None:
        raise FolderError(tr("There's no library folder {folder_id}.", folder_id=folder_id))
    if f.read_only:
        raise FolderError(tr("“{name}” is read-only, so new files can't go there.", name=f.name))


def check_new_path(session: Session, path: str, *, folder_id: int | None = None) -> Path:
    """A path for a new or edited folder: an existing folder, not the data
    folder, and not inside another folder or around one."""
    raw = (path or "").strip()
    if not raw:
        raise FolderError(tr("Type the folder's path."))
    try:
        # (Admin only: see the folder check below.)
        # codeql[py/path-injection]
        p = typed_path.typed(raw)
    except typed_path.NotAPath as e:
        raise FolderError(str(e)) from e
    if not p.is_absolute():
        raise FolderError(tr("Use the full path, starting from the top (like /mnt/roms2)."))
    # (Admin only (POST/PATCH /api/library-folders): the admin adds a library
    # folder, which can be anywhere on the disk; the checks around it keep it
    # off the data folder and out of other library folders.)
    # codeql[py/path-injection]
    if not p.is_dir():
        raise FolderError(tr("{p} isn't a folder Arcadarr can see.", p=p))
    new = _norm(p)
    data = _norm(settings.data_dir)
    if _under(new, data) or _under(data, new):
        raise FolderError(tr("That's Arcadarr's own data folder, or holds it. Pick another."))
    for f in all_folders(session):
        if f.id == folder_id:
            continue
        root = path_of(f)
        if root is None:
            continue
        other = _norm(root)
        if _under(new, other):
            raise FolderError(tr("That's inside “{name}”. One folder can't sit inside another.", name=f.name))
        if _under(other, new):
            raise FolderError(tr("That holds “{name}”. One folder can't sit inside another.", name=f.name))
    return p


def read_only_path(session: Session, path: str | Path | None) -> LibraryFolder | None:
    """The read-only folder ``path`` sits in, or None."""
    f = folder_of(path, all_folders(session))
    return f if f is not None and f.read_only else None


def system_choices(session: Session) -> dict[str, int]:
    """{system slug: folder id} for systems with their own folder."""
    rows = session.execute(
        select(Platform.slug, Platform.library_folder_id).where(Platform.library_folder_id.is_not(None))
    )
    return {slug: fid for slug, fid in rows}
