"""Queue watcher loop.

Every tick, ask the active client what it's working on. For any job
whose info-hash matches a Grab we recorded:

- If the job is still downloading, mirror its state onto the Grab.
- If the job has completed, wait until its files are on this machine
  (a seedbox copy job can bring them home minutes or hours later), then
  run the import pipeline and mark the Grab IMPORTED. The torrent is left
  in the client (hardlink + seeding strategy lands later).

Paths the client reports go through the remote path mappings in
Settings > Download clients, so a client on another machine works.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from sqlalchemy import select

from .. import download
from ..config import settings
from ..db import SessionLocal
from ..models import Grab, GrabStatus
from . import download_care, remote_paths
from . import events as events_bus
from .import_pipeline import import_grab
from .library_folders import OfflineFolder

log = logging.getLogger(__name__)

# Client states (lower-cased) that mean "finished downloading". A job at
# 100% progress counts as finished whatever its state; this set also catches
# finished jobs whose progress the client rounds down.
COMPLETED_STATES = {
    # qBittorrent 4 and 5 (5 renamed pausedUP to stoppedUP)
    "uploading",
    "stalledup",
    "queuedup",
    "forcedup",
    "checkingup",
    "pausedup",
    "stoppedup",
    # Transmission and Deluge
    "seed-wait",
    "seeding",
    # SABnzbd and generic
    "completed",
    "complete",
    "downloaded",
}
# Not here on purpose: Transmission's and Deluge's plain "stopped"/"paused",
# which also describe a half-finished download someone paused.


def _is_finished(job) -> bool:
    """True once the client has the whole download."""
    return job.progress >= 0.999 or (job.state or "").lower() in COMPLETED_STATES


# Folders a copy job keeps its unfinished files in (rsync's --partial-dir
# default and its delay-updates folder). Files inside don't count as landed.
_PARTIAL_DIRS = {".~tmp~"}

# Grab ids already logged as waiting, so the log says it once per grab.
_waiting_logged: set[int] = set()


def _content_path(job, pairs: list[tuple[str, str]]) -> Path:
    """Where this job's files should be on this machine."""
    if job.content_path:
        return Path(remote_paths.to_local(job.content_path, pairs))
    base = Path(remote_paths.to_local(job.save_path, pairs))
    candidate = base / job.name
    return candidate if candidate.exists() else base


def _landed(path: Path, size_bytes: int | None) -> bool:
    """True once the download's files are all on this machine.

    A finished torrent on a seedbox can take a while to be copied home. Until
    the local copy holds at least the torrent's size (files still inside a
    copy job's partial folders don't count), the grab keeps waiting and the
    next tick looks again, instead of failing the import for good.
    """
    try:
        if path.is_file():
            have = path.stat().st_size
        elif path.is_dir():
            have = 0
            for dirpath, dirnames, filenames in os.walk(path):
                dirnames[:] = [d for d in dirnames if d not in _PARTIAL_DIRS]
                for name in filenames:
                    have += (Path(dirpath) / name).stat().st_size
        else:
            return False
    except OSError:
        return False
    return have > 0 and (not size_bytes or have >= size_bytes)


def run_queue_watcher() -> dict:
    """One-shot scan. Returns ``{matched, imported, failed}``."""
    summary = {"matched": 0, "imported": 0, "failed": 0}
    client = download.get_active_client()
    if client is None:
        return summary

    try:
        jobs = client.list()
    except Exception:
        return summary

    library_root = (settings.library_dir or settings.data_dir).resolve()
    pairs = remote_paths.configured()

    with SessionLocal() as s:
        active_grabs = {
            g.info_hash: g
            for g in s.scalars(
                select(Grab).where(
                    Grab.status.in_((GrabStatus.GRABBED, GrabStatus.DOWNLOADING, GrabStatus.IMPORTING))
                )
            ).all()
            if g.info_hash
        }

        for job in jobs:
            if not job.info_hash:
                continue
            grab = active_grabs.get(job.info_hash)
            if grab is None:
                continue
            summary["matched"] += 1

            done = _is_finished(job)

            if not done:
                grab.status = GrabStatus.DOWNLOADING
                continue

            save_path = job.save_path
            if not save_path:
                grab.status = GrabStatus.FAILED
                grab.failure_reason = "Download client returned no save_path"
                summary["failed"] += 1
                from . import digest as _digest

                _digest.record_grab_failed(
                    title=getattr(grab, "release_title", "?"),
                    reason="Download client returned no save_path",
                )
                continue

            content = _content_path(job, pairs)
            if not _landed(content, job.size_bytes):
                # Finished in the client, but not on this machine yet.
                grab.status = GrabStatus.DOWNLOADING
                if grab.id not in _waiting_logged:
                    _waiting_logged.add(grab.id)
                    log.info(
                        "Download finished in the client; waiting for its files at %s "
                        "(check Settings > Download clients > Remote path mappings if "
                        "they never appear): %s",
                        content,
                        job.name,
                    )
                continue
            _waiting_logged.discard(grab.id)
            resolved = content.resolve()
            if not _within(resolved, library_root) and not _within(resolved, settings.data_dir.resolve()):
                # The client is downloading outside any path Arcadarr controls;
                # we still allow imports if the file simply happens to live in
                # client storage that the operator points at via library_dir.
                pass

            grab.status = GrabStatus.IMPORTING
            try:
                edition = import_grab(s, grab, content)
            except OfflineFolder as e:
                # Tried again on the next check; never written elsewhere.
                grab.status = GrabStatus.DOWNLOADING
                if grab.id not in _waiting_logged:
                    _waiting_logged.add(grab.id)
                    log.warning("%s", e)
                continue
            if edition is None:
                summary["failed"] += 1
            else:
                summary["imported"] += 1

        # Stalled / errored / vanished downloads, seeding rules, finished
        # public torrents (services.download_care). Only after a successful
        # listing, so an unreachable client never looks like "all gone".
        s.flush()
        try:
            from ..models import _utcnow

            by_hash = {j.info_hash: j for j in jobs if j.info_hash}
            care = download_care.run(s, client, by_hash, _utcnow())
            if any(care.values()):
                log.info("download care: %s", care)
        except Exception:
            log.exception("download care pass failed")

        s.commit()

    if summary["matched"] or summary["imported"]:
        events_bus.publish(
            "queue_tick",
            matched=summary["matched"],
            imported=summary["imported"],
            failed=summary["failed"],
        )
    if summary["imported"]:
        events_bus.publish("library_changed", reason="queue_watcher")
    return summary


def _within(p: Path, root: Path) -> bool:
    try:
        p.relative_to(root)
        return True
    except ValueError:
        return False


async def queue_watcher_loop() -> None:
    import asyncio
    import time as _time

    from . import intervals, loop_status

    while True:
        try:
            if intervals.is_enabled("queue_watcher"):
                started = _time.time()
                summary = await asyncio.to_thread(run_queue_watcher)
                loop_status.record_run(
                    "queue_watcher",
                    started_at=started,
                    ok=True,
                    message=(f"matched {summary['matched']}, imported {summary['imported']}"),
                    detail=summary,
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            loop_status.record_run("queue_watcher", ok=False, message=str(e))

        delay = intervals.get_interval("queue_watcher")
        loop_status.schedule_next("queue_watcher", _time.time() + delay)
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
