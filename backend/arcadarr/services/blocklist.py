"""Sonarr/Radarr-style blocklist.

A release lands here when the indexer or the download client refused it, or
its download stalled, errored or vanished. The grab sweep never picks a
blocklisted release again for that game; removing the entry (Activity page)
allows it again.

One exception: an indexer's grab limit (HTTP 429, "limit reached") is not the
release's fault, so that failure keeps the release aside for LIMIT_HOURS
instead of blocklisting it.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import BlocklistEntry, Grab, GrabStatus

LIMIT_HOURS = 20


def is_limit_error(message: str | None) -> bool:
    m = (message or "").lower()
    return (
        "http 429" in m
        or " 429" in m
        or "grab limit" in m
        or "limit reached" in m
        or "too many requests" in m
    )


def add(
    session: Session,
    game_id: int,
    release_title: str | None,
    indexer_name: str | None,
    reason: str | None,
) -> BlocklistEntry | None:
    """Add an entry unless the same (game, title) is already there. Flushes so
    a second add in the same session sees it; caller commits."""
    if not release_title:
        return None
    existing = session.scalar(
        select(BlocklistEntry).where(
            BlocklistEntry.game_id == game_id,
            BlocklistEntry.release_title == release_title,
        )
    )
    if existing is not None:
        return existing
    entry = BlocklistEntry(
        game_id=game_id,
        release_title=release_title,
        indexer_name=indexer_name,
        reason=(reason or "")[:2000] or None,
    )
    session.add(entry)
    session.flush()
    return entry


def skip_titles(session: Session, game_id: int, now: datetime) -> set[str]:
    """Release titles the sweep must not pick for this game: blocklisted ones,
    plus ones that hit an indexer's grab limit in the last LIMIT_HOURS."""
    titles = set(
        session.scalars(select(BlocklistEntry.release_title).where(BlocklistEntry.game_id == game_id)).all()
    )
    cutoff = now - timedelta(hours=LIMIT_HOURS)
    for title, reason, created in session.execute(
        select(Grab.release_title, Grab.failure_reason, Grab.created_at).where(
            Grab.game_id == game_id, Grab.status == GrabStatus.FAILED
        )
    ).all():
        if is_limit_error(reason) and created is not None and created >= cutoff:
            titles.add(title)
    return titles
