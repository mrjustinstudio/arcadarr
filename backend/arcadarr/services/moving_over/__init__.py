"""Moving over from another app (ES-DE, LaunchBox, RomM): the shared part.

An importer reads the other app's files into ``Found`` rows. Then:

1. **Preview** (``preview``): each row is matched against the library -
   ``already`` (an edition at that path), ``match`` (by checksum, then by
   system and name), ``choose`` (several games with that name), ``new``, or
   ``unknown`` (a system Arcadarr doesn't know). Nothing is saved.
2. **Confirm** (``apply``): a backup first, then games, files (only where
   Arcadarr can see them, inside a library folder; nothing is moved),
   collections, the "Favourites" collection and play counts (into the
   RetroCouch player the person picks). Added games are unmonitored unless
   the person ticks "Monitor what's added".
3. Safe to repeat: an edition at the same path, a game already in a
   collection, and the higher play count / later date are no-ops the second
   time.
4. What didn't come across (ratings, notes, hidden, unknown systems, files
   Arcadarr can't see...) is listed with its value, and can be saved as CSV.

One job at a time runs in a background thread (``start_preview``,
``confirm``, ``cancel``, ``state``). Uploaded files live in
``<data>/moving-over/`` and are deleted after the run, on Cancel, and at the
next start (``cleanup``).
"""

from __future__ import annotations

import csv
import hashlib
import io
import logging
import shutil
import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import insert, select

from ...config import settings
from ...db import SessionLocal
from ...models import (
    MAX_TITLE,
    Collection,
    CouchPlay,
    CouchProfile,
    Edition,
    EditionSource,
    Game,
    Platform,
    VerificationStatus,
    collection_game,
    title_fits,
)
from ...words import tr
from .. import game_status, library_folders
from ..dat_catalog import _slug, normalize, parse_title

log = logging.getLogger("arcadarr.moving_over")

FAVOURITES = "Favourites"
HASH_MAX_BYTES = 512 * 1024**2
COMMIT_EVERY = 500


@dataclass
class Found:
    """One game as the other app has it."""

    key: str  # unique in this run
    title: str
    system: str | None  # Arcadarr's platform slug, None when unknown
    system_label: str  # the other app's name for the system
    path: str | None = None  # the file as Arcadarr sees it
    source_path: str | None = None  # the file as the other app has it
    sha1: str | None = None
    favourite: bool = False
    collections: list[str] = field(default_factory=list)
    play_count: int = 0
    last_played: datetime | None = None
    seconds_played: int = 0
    # Things Arcadarr has nowhere for: {"rating": "0.8", "hidden": "true"}
    not_brought: dict[str, str] = field(default_factory=dict)


@dataclass
class Leftover:
    """A line of the "didn't come across" list."""

    title: str
    system: str
    what: str
    value: str
    why: str


@dataclass
class Read:
    """What an importer found."""

    source: str  # "ES-DE"
    games: list[Found]
    leftovers: list[Leftover] = field(default_factory=list)


# ---- matching -----------------------------------------------------------------


def _key(title: str) -> str:
    return normalize(parse_title(title).base) or normalize(title)


def _sha1(path: Path) -> str | None:
    try:
        if path.stat().st_size > HASH_MAX_BYTES:
            return None
        # (the dats' hash, to match them; not for security)
        # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
        h = hashlib.sha1(usedforsecurity=False)  # noqa: S324 - the dats' hash, not for security
        with open(path, "rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _visible(path: str | None) -> bool:
    if not path:
        return False
    try:
        return Path(path).is_file()
    except OSError:
        return False


def preview(read: Read, *, stopping: Callable[[], bool] = lambda: False, progress=None) -> list[dict]:
    """Each found game with what Confirm would do. Saves nothing."""
    rows: list[dict] = []
    with SessionLocal() as s:
        platforms = {p.slug: p for p in s.scalars(select(Platform))}
        by_path = {e.file_path: e.game_id for e in s.scalars(select(Edition))}
        by_hash: dict[str, int] = {}
        for e in s.scalars(select(Edition).where(Edition.verification_hash.is_not(None))):
            by_hash.setdefault(e.verification_hash.lower(), e.game_id)
        names: dict[tuple[int, str], list[Game]] = {}
        for g in s.scalars(select(Game)):
            names.setdefault((g.platform_id, _key(g.title)), []).append(g)
        folders = library_folders.all_folders(s)
        for i, f in enumerate(read.games):
            if stopping():
                break
            if progress:
                progress(i + 1, len(read.games))
            row = {
                "key": f.key,
                "title": f.title,
                "system": f.system,
                "system_label": f.system_label,
                "path": f.path,
                "source_path": f.source_path,
                "visible": _visible(f.path),
                "in_library": bool(f.path) and library_folders.folder_of(f.path, folders) is not None,
                "status": "new",
                "game_id": None,
                "candidates": [],
            }
            platform = platforms.get(f.system or "")
            if platform is None:
                row["status"] = "unknown"
                rows.append(row)
                continue
            if f.path and f.path in by_path:
                row.update(status="already", game_id=by_path[f.path])
                rows.append(row)
                continue
            sha1 = (f.sha1 or "").lower() or (_sha1(Path(f.path)) if row["visible"] else None)
            if sha1 and sha1 in by_hash:
                row.update(status="match", game_id=by_hash[sha1], how="checksum")
                rows.append(row)
                continue
            same = names.get((platform.id, _key(f.title)), [])
            if len(same) == 1:
                row.update(status="match", game_id=same[0].id, how="name")
            elif len(same) > 1:
                row.update(status="choose", candidates=[{"id": g.id, "title": g.title} for g in same])
            rows.append(row)
    return rows


def summary(rows: list[dict]) -> dict:
    out = {"already": 0, "match": 0, "choose": 0, "new": 0, "unknown": 0}
    for r in rows:
        out[r["status"]] += 1
    out["with_file"] = sum(1 for r in rows if r["visible"] and r["in_library"])
    return out


# ---- confirm ------------------------------------------------------------------


def _collection(s, name: str, cache: dict[str, Collection]) -> Collection:
    slug = _slug(name)[:64] or "collection"
    if slug in cache:
        return cache[slug]
    row = s.scalar(select(Collection).where(Collection.slug == slug))
    if row is None:
        row = Collection(slug=slug, name=name[:128])
        s.add(row)
        s.flush()
    cache[slug] = row
    return row


def _player(s, player: dict | None) -> CouchProfile | None:
    if not player:
        return None
    if player.get("id"):
        return s.get(CouchProfile, int(player["id"]))
    name = (player.get("name") or "").strip()[:64]
    if not name:
        return None
    row = s.scalar(select(CouchProfile).where(CouchProfile.name_key == name.lower()))
    if row is None:
        row = CouchProfile(name=name, name_key=name.lower())
        s.add(row)
        s.flush()
    return row


def apply(
    read: Read,
    rows: list[dict],
    *,
    monitor: bool = False,
    choices: dict[str, int | str] | None = None,
    player: dict | None = None,
    stopping: Callable[[], bool] = lambda: False,
    progress=None,
) -> dict:
    """Save what the preview showed. ``choices`` answers the "choose one"
    rows: a game id, "new" or "skip" (unanswered ones are skipped)."""
    choices = choices or {}
    found = {f.key: f for f in read.games}
    done = {"games_added": 0, "files_added": 0, "matched": 0, "collections": 0, "plays": 0, "skipped": 0}
    leftovers = list(read.leftovers)
    with SessionLocal() as s:
        platforms = {p.slug: p for p in s.scalars(select(Platform))}
        cache: dict[str, Collection] = {}
        profile = _player(s, player)
        known_paths = set(s.scalars(select(Edition.file_path)))
        in_coll = set(s.execute(select(collection_game.c.collection_id, collection_game.c.game_id)).all())
        touched: dict[int, Game] = {}
        pending = 0
        for i, row in enumerate(rows):
            if stopping():
                break
            if progress:
                progress(i + 1, len(rows))
            f = found.get(row["key"])
            if f is None:
                continue
            label = f.system_label or f.system or ""
            for what, value in f.not_brought.items():
                leftovers.append(Leftover(f.title, label, what, value, "Arcadarr has nowhere for it"))
            status = row["status"]
            if status == "unknown":
                leftovers.append(
                    Leftover(f.title, label, "game", f.source_path or f.title, "system Arcadarr doesn't know")
                )
                done["skipped"] += 1
                continue
            game: Game | None = None
            if status == "choose":
                pick = choices.get(row["key"], "skip")
                if pick == "skip":
                    leftovers.append(
                        Leftover(f.title, label, "game", f.title, "several games match; none chosen")
                    )
                    done["skipped"] += 1
                    continue
                if pick != "new":
                    game = s.get(Game, int(pick))
            elif row.get("game_id"):
                game = s.get(Game, int(row["game_id"]))
            if game is None:
                platform = platforms[f.system]
                title = parse_title(f.title).base or f.title
                if not title_fits(title):
                    leftovers.append(
                        Leftover(
                            f.title[:80],
                            label,
                            "game",
                            f.title[:80],
                            f"title longer than {MAX_TITLE} characters",
                        )
                    )
                    done["skipped"] += 1
                    continue
                game = Game(title=title, slug=_slug(title), platform_id=platform.id, monitored=monitor)
                s.add(game)
                s.flush()
                done["games_added"] += 1
            else:
                done["matched"] += 1
            touched[game.id] = game
            # The file: only where Arcadarr can see it, inside a library
            # folder, and never twice.
            if f.path and f.path not in known_paths:
                if row.get("visible") and row.get("in_library"):
                    p = Path(f.path)
                    info = parse_title(p.stem)
                    s.add(
                        Edition(
                            game_id=game.id,
                            file_path=f.path,
                            file_size=p.stat().st_size,
                            region=info.regions[0] if info.regions else "Unknown",
                            verification_status=VerificationStatus.UNVERIFIED,
                            source=EditionSource.MANUAL,
                        )
                    )
                    known_paths.add(f.path)
                    done["files_added"] += 1
                else:
                    why = (
                        "Arcadarr can't see this file"
                        if not row.get("visible")
                        else "not in a library folder"
                    )
                    leftovers.append(Leftover(f.title, label, "file", f.source_path or f.path, why))
            names = list(f.collections) + ([FAVOURITES] if f.favourite else [])
            for name in names:
                c = _collection(s, name, cache)
                if (c.id, game.id) not in in_coll:
                    s.execute(insert(collection_game).values(collection_id=c.id, game_id=game.id))
                    in_coll.add((c.id, game.id))
                    done["collections"] += 1
            if f.play_count or f.last_played or f.seconds_played:
                if profile is None:
                    leftovers.append(
                        Leftover(
                            f.title, label, "play count", str(f.play_count), "no RetroCouch player chosen"
                        )
                    )
                else:
                    play = s.get(CouchPlay, (profile.id, game.id))
                    if play is None:
                        play = CouchPlay(
                            profile_id=profile.id,
                            game_id=game.id,
                            play_count=0,
                            seconds_played=0,
                            last_played_at=f.last_played or datetime(1970, 1, 1),
                        )
                        s.add(play)
                    play.play_count = max(play.play_count or 0, f.play_count)
                    play.seconds_played = max(play.seconds_played or 0, f.seconds_played)
                    if f.last_played and (play.last_played_at is None or f.last_played > play.last_played_at):
                        play.last_played_at = f.last_played
                    done["plays"] += 1
            pending += 1
            if pending >= COMMIT_EVERY:
                _finish(s, touched)
                touched, pending = {}, 0
        _finish(s, touched)
    done["leftovers"] = len(leftovers)
    return {"done": done, "leftovers": [asdict(x) for x in leftovers]}


def _finish(s, touched: dict[int, Game]) -> None:
    s.flush()
    for g in touched.values():
        game_status.recompute(g, session=s)
    s.commit()


def leftovers_csv(leftovers: list[dict]) -> str:
    from ...csvsafe import spreadsheet_row

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["title", "system", "what", "value", "why"])
    for x in leftovers:
        w.writerow(spreadsheet_row([x["title"], x["system"], x["what"], x["value"], x["why"]]))
    return buf.getvalue()


# ---- the job ------------------------------------------------------------------


def upload_dir() -> Path:
    return Path(settings.data_dir) / "moving-over"


def cleanup() -> None:
    """Delete uploaded copies left from a run that didn't finish (at start)."""
    shutil.rmtree(upload_dir(), ignore_errors=True)


@dataclass
class Job:
    id: str
    source: str
    phase: str = "reading"  # reading / preview / saving / done / failed / cancelled
    done_count: int = 0
    total: int = 0
    message: str = ""
    rows: list[dict] = field(default_factory=list)
    result: dict | None = None
    read: Read | None = None
    work_dir: Path | None = None


_lock = threading.Lock()
_job: Job | None = None
_stop = threading.Event()
_thread: threading.Thread | None = None


class Busy(RuntimeError):
    pass


def state() -> dict | None:
    with _lock:
        if _job is None:
            return None
        j = _job
        out = {
            "id": j.id,
            "source": j.source,
            "phase": j.phase,
            "done": j.done_count,
            "total": j.total,
            "message": j.message,
        }
        if j.phase in ("preview", "saving", "done"):
            out["summary"] = summary(j.rows)
            out["rows"] = j.rows
        if j.result is not None:
            out["result"] = j.result["done"]
            out["leftovers"] = j.result["leftovers"]
        elif j.read is not None and j.phase == "preview":
            out["leftovers"] = [asdict(x) for x in j.read.leftovers]
        return out


def _progress(done: int, total: int) -> None:
    with _lock:
        if _job is not None:
            _job.done_count, _job.total = done, total


def _drop_files(job: Job) -> None:
    if job.work_dir is not None:
        shutil.rmtree(job.work_dir, ignore_errors=True)
        job.work_dir = None


def _run(fn) -> None:
    global _thread
    _stop.clear()
    _thread = threading.Thread(target=fn, name="moving-over", daemon=True)
    _thread.start()


def new_work_dir() -> Path:
    d = upload_dir() / uuid.uuid4().hex
    d.mkdir(parents=True, exist_ok=True)
    return d


def start_preview(source: str, reader: Callable[[], Read], work_dir: Path | None = None) -> dict:
    """Read the other app's files and match them, in the background."""
    global _job
    with _lock:
        if _job is not None and _job.phase in ("reading", "saving"):
            if work_dir is not None:
                shutil.rmtree(work_dir, ignore_errors=True)
            raise Busy(tr("Another move is running. Wait for it, or cancel it."))
        if _job is not None:
            _drop_files(_job)
        _job = job = Job(id=uuid.uuid4().hex[:12], source=source, work_dir=work_dir)

    def work():
        try:
            read = reader()
            rows = preview(read, stopping=_stop.is_set, progress=_progress)
            with _lock:
                if _stop.is_set():
                    return
                job.read, job.rows, job.phase = read, rows, "preview"
        except Exception as e:  # noqa: BLE001 - shown on the page
            log.warning("moving over from %s failed: %s", source, e)
            with _lock:
                job.phase, job.message = "failed", str(e)
            _drop_files(job)

    _run(work)
    return state() or {}


def confirm(*, monitor: bool, choices: dict, player: dict | None) -> dict:
    """Back up, then save the preview, in the background."""
    with _lock:
        job = _job
        if job is None or job.phase != "preview":
            raise Busy(tr("There's no preview to confirm."))
        job.phase, job.done_count = "saving", 0

    def work():
        from .. import backup

        try:
            backup.run_backup()
            result = apply(
                job.read, job.rows, monitor=monitor, choices=choices, player=player,
                stopping=_stop.is_set, progress=_progress,
            )  # fmt: skip
            with _lock:
                job.result, job.phase = result, ("cancelled" if _stop.is_set() else "done")
            log.info("Moved over from %s: %s", job.source, result["done"])
        except Exception as e:  # noqa: BLE001
            log.warning("saving the move from %s failed: %s", job.source, e)
            with _lock:
                job.phase, job.message = "failed", str(e)
        finally:
            _drop_files(job)

    _run(work)
    return state() or {}


def cancel() -> dict | None:
    """Stop a running job (what's saved stays saved) and drop the upload."""
    global _job
    _stop.set()
    if _thread is not None:
        _thread.join(timeout=10)
    with _lock:
        job = _job
        if job is not None:
            _drop_files(job)
            if job.phase in ("reading", "preview"):
                _job = None
                return None
            if job.phase == "saving":
                job.phase = "cancelled"
    return state()


def wait(timeout: float | None = None) -> None:
    """For tests: until the background step ends."""
    if _thread is not None:
        _thread.join(timeout)


def reset_for_tests() -> None:
    global _job, _thread
    cancel()
    with _lock:
        _job, _thread = None, None
