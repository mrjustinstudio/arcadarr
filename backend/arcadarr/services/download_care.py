"""Look after Arcadarr's downloads between grab and import, the way Sonarr and
Radarr's "Completed / Failed Download Handling" does.

Runs after the queue watcher's imports, on the same client listing:

1. Stalled or failed downloads. A download whose progress hasn't moved for
   ``download_care.stalled_hours`` (default 6; 0 = off), or that the client
   reports as errored, is handled like this:

   * public site: the grab is marked failed, the release goes on the
     blocklist, the torrent and its files are removed from the client, and
     the game is searched again right away (another release gets its turn);
   * private tracker or unknown: never removed (private trackers count a
     removed download against you). The grab is only flagged, with the reason
     in its failure text, and a notification goes out, once.

   Paused, stopped or queued downloads don't count as stalled: the clock
   restarts when they run again. A finished download waiting for its files
   to be copied home is never judged. A download that disappears from the
   client for MISSING_MINUTES is dropped (failed, not blocklisted) and the
   game is searched again.

2. Seeding rules (services.seeding), when turned on: any torrent whose share
   limits don't match its site's rule gets them set.

3. Finished public downloads: once imported and done seeding (the client
   stopped it at its goal), the torrent and its files are removed from the
   client when ``download_care.remove_completed_public`` is on (default off).
   Private-tracker torrents are never removed by Arcadarr.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Game, Grab, GrabStatus
from . import blocklist, knobs, search_backoff, seeding

log = logging.getLogger(__name__)

STALLED_HOURS_DEFAULT = 6
MISSING_MINUTES = 10
MISSING_MARK = -1.0  # progress_seen value: "not in the client since progress_changed_at"
FLAG_PREFIX = "Flagged: "

# Client states, lower-cased as the download clients report them to us.
ERROR_STATES = {"error", "missingfiles"}
# The clock doesn't run while a download is held on purpose.
HELD_STATES = {
    # qBittorrent
    "pauseddl",
    "stoppeddl",
    "queueddl",
    "checkingdl",
    "checkingresumedata",
    "moving",
    "allocating",
    # Transmission
    "stopped",
    "check-wait",
    "checking",
    "download-wait",
    # Deluge
    "paused",
    "queued",
}
# A finished torrent the client stopped once it reached its seeding goal.
SEED_DONE_STATES = {"pausedup", "stoppedup", "stopped", "paused"}

ACTIVE_STATES = (GrabStatus.GRABBED, GrabStatus.DOWNLOADING)


def stalled_hours() -> int:
    return knobs.get_int("download_care.stalled_hours", STALLED_HOURS_DEFAULT, lo=0, hi=720)


def remove_public_enabled() -> bool:
    return knobs.get_bool("download_care.remove_completed_public", False)


def _finished(job) -> bool:
    from .queue_watcher import _is_finished

    return _is_finished(job)


def run(session: Session, client, by_hash: dict, now: datetime) -> dict:
    """One pass. ``by_hash`` = every job the client listed, by info hash (the
    listing must have succeeded). Never raises for one download's trouble;
    the caller commits."""
    out = {"failed": 0, "flagged": 0, "limits_set": 0, "removed": 0}
    pmap: dict | None = None

    def privacy(grab: Grab) -> bool | None:
        nonlocal pmap
        if grab.private is not None:
            return grab.private
        if pmap is None:
            pmap = seeding.privacy_map()
        value = seeding.is_private(grab.indexer_name, pmap)
        if value is not None:
            grab.private = value
        return value

    # 1. Downloads still in flight.
    hours = stalled_hours()
    active = session.scalars(
        select(Grab).where(Grab.status.in_(ACTIVE_STATES), Grab.info_hash.is_not(None))
    ).all()
    for grab in active:
        job = by_hash.get(grab.info_hash)
        try:
            if job is None:
                if grab.progress_seen != MISSING_MARK:
                    grab.progress_seen = MISSING_MARK
                    grab.progress_changed_at = now
                elif grab.progress_changed_at and now - grab.progress_changed_at >= timedelta(
                    minutes=MISSING_MINUTES
                ):
                    _drop_missing(session, grab, now)
                    out["failed"] += 1
                continue
            if _finished(job):
                continue  # import waits for the local copy; nothing to judge
            state = (job.state or "").lower()
            reason = None
            if state in ERROR_STATES:
                reason = f"The download client reports the download as {job.state}"
            else:
                progress = float(job.progress or 0.0)
                seen = grab.progress_seen
                if seen is None or seen == MISSING_MARK or progress > seen + 1e-6 or state in HELD_STATES:
                    grab.progress_seen = progress
                    grab.progress_changed_at = now
                elif grab.progress_changed_at is None:
                    grab.progress_changed_at = now
                elif hours > 0 and now - grab.progress_changed_at >= timedelta(hours=hours):
                    reason = f"No download progress for {hours} hours (stuck at {progress * 100:.0f}%)"
            if reason is None:
                continue
            if seeding.treat_as_private(privacy(grab)):
                if not (grab.failure_reason or "").startswith(FLAG_PREFIX):
                    grab.failure_reason = (
                        f"{FLAG_PREFIX}{reason}. Left in the download client: "
                        "private-tracker downloads are never removed."
                    )
                    _notify(session, grab, grab.failure_reason)
                    out["flagged"] += 1
            else:
                _fail_public(session, client, grab, reason, now)
                out["failed"] += 1
        except Exception:
            log.exception("download care: grab %s", grab.id)

    # 2. Seeding rules, for every torrent Arcadarr still has in the client.
    session.flush()
    if seeding.rules_enabled() and by_hash and hasattr(client, "set_share_limits"):
        live = session.scalars(
            select(Grab).where(
                Grab.info_hash.in_(list(by_hash.keys())),
                Grab.status.in_(
                    (GrabStatus.GRABBED, GrabStatus.DOWNLOADING, GrabStatus.IMPORTING, GrabStatus.IMPORTED)
                ),
                Grab.removed_from_client_at.is_(None),
            )
        ).all()
        done: set[str] = set()
        for grab in live:
            if grab.info_hash in done:
                continue
            job = by_hash.get(grab.info_hash)
            if job is None:
                continue
            private = privacy(grab)
            if not seeding.limits_match(job, private) and seeding.apply(client, grab.info_hash, private):
                out["limits_set"] += 1
            done.add(grab.info_hash)

    # 3. Finished public downloads.
    session.flush()
    if remove_public_enabled():
        finished = session.scalars(
            select(Grab).where(
                Grab.status == GrabStatus.IMPORTED,
                Grab.info_hash.is_not(None),
                Grab.removed_from_client_at.is_(None),
            )
        ).all()
        for grab in finished:
            if privacy(grab) is not False:
                continue  # private / unknown: never removed
            job = by_hash.get(grab.info_hash)
            if job is None:
                grab.removed_from_client_at = now  # already gone
                continue
            if (job.state or "").lower() not in SEED_DONE_STATES or not _finished(job):
                continue  # still seeding towards its goal
            try:
                client.remove(grab.info_hash, delete_files=True)
                grab.removed_from_client_at = now
                out["removed"] += 1
                log.info(
                    "download care: removed finished public torrent for grab %d (%s)",
                    grab.id,
                    grab.release_title,
                )
            except Exception as e:
                log.warning("download care: could not remove torrent for grab %d: %s", grab.id, e)

    return out


def _search_again(session: Session, grab: Grab) -> None:
    from . import game_status

    game = session.get(Game, grab.game_id)
    if game is None:
        return
    search_backoff.reset(game)
    session.flush()
    game_status.recompute(game, session=session)


def _fail_public(session: Session, client, grab: Grab, reason: str, now: datetime) -> None:
    grab.status = GrabStatus.FAILED
    grab.failure_reason = reason
    blocklist.add(session, grab.game_id, grab.release_title, grab.indexer_name, reason)
    try:
        client.remove(grab.info_hash, delete_files=True)
        grab.removed_from_client_at = now
    except Exception as e:
        log.warning("download care: could not remove failed torrent for grab %d: %s", grab.id, e)
    _search_again(session, grab)
    _notify(session, grab, f"{reason}. Removed and blocklisted; another release will be searched.")
    log.info("download care: grab %d failed (%s): %s", grab.id, grab.release_title, reason)


def _drop_missing(session: Session, grab: Grab, now: datetime) -> None:
    reason = f"The download disappeared from the download client (gone for {MISSING_MINUTES}+ minutes)"
    grab.status = GrabStatus.FAILED
    grab.failure_reason = reason
    grab.removed_from_client_at = now
    _search_again(session, grab)
    _notify(session, grab, reason + ". It will be searched again.")
    log.info("download care: grab %d dropped: %s", grab.id, reason)


def _notify(session: Session, grab: Grab, reason: str) -> None:
    from . import digest
    from . import notifications as _notify_mod

    game = session.get(Game, grab.game_id)
    title = game.title if game is not None else grab.release_title
    try:
        _notify_mod.emit("grab_failed", title=title, reason=reason)
        digest.record_grab_failed(title=title, reason=reason)
    except Exception:
        log.exception("download care: could not send the notification for grab %d", grab.id)
