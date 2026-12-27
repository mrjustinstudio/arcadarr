"""Rescan loop — refreshes stale metadata for games already in the library.

A game is "stale" when ``last_refreshed_at`` is unset or older than
``RESCAN_AGE_DAYS``. For each stale game, we look up the matching
candidate at whichever provider holds an id for it (igdb_id /
thegamesdb_id / mobygames_id / screenscraper_id), apply the new
fields except those listed in ``field_locks``, and stamp
``last_refreshed_at``.

We process at most ``RESCAN_BATCH_SIZE`` games per tick to stay polite
to provider rate limits. Cover-art download is triggered when
``cover_url`` changes.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import or_, select

from .. import metadata
from ..db import SessionLocal
from ..models import Game
from . import covers
from . import events as events_bus

RESCAN_AGE_DAYS = 30
RESCAN_BATCH_SIZE = 25

PROVIDER_ID_FIELDS = (
    ("igdb", "igdb_id"),
    ("thegamesdb", "thegamesdb_id"),
    ("mobygames", "mobygames_id"),
    ("screenscraper", "screenscraper_id"),
)

REFRESHABLE_FIELDS = (
    "cover_url",
    "description",
    "developer",
    "publisher",
    "release_date",
    "rating",
)


def _stale_games(s, *, batch_size: int) -> Sequence[Game]:
    from ..models import _utcnow

    cutoff = _utcnow() - timedelta(days=RESCAN_AGE_DAYS)
    stmt = (
        select(Game)
        .where(or_(Game.last_refreshed_at.is_(None), Game.last_refreshed_at < cutoff))
        .order_by(Game.last_refreshed_at.is_not(None), Game.last_refreshed_at)
        .limit(batch_size)
    )
    return s.scalars(stmt).all()


def _apply_candidate(game: Game, candidate, *, locks: set[str]) -> bool:
    """Update writable fields on ``game`` from ``candidate``. Returns
    True when something actually changed."""
    changed = False
    for field in REFRESHABLE_FIELDS:
        if field in locks:
            continue
        new_value = getattr(candidate, field, None)
        if new_value is None:
            continue
        # ``release_date`` candidates may come back as a string; only
        # write when the model can take it. We let SQLAlchemy do the
        # coercion for everything else.
        if field == "release_date":
            from .dates import parse_partial_date

            try:
                parsed = parse_partial_date(new_value) if isinstance(new_value, str) else new_value
            except NotImplementedError:
                parsed = new_value if not isinstance(new_value, str) else None
            if parsed is None:
                continue
            new_value = parsed
        if getattr(game, field) != new_value:
            setattr(game, field, new_value)
            changed = True
    return changed


def run_rescan(*, batch_size: int = RESCAN_BATCH_SIZE) -> dict:
    """One-shot rescan. Returns ``{considered, refreshed, errors}``."""
    from ..models import _utcnow

    summary = {"considered": 0, "refreshed": 0, "errors": 0}
    with SessionLocal() as s:
        games = _stale_games(s, batch_size=batch_size)
        summary["considered"] = len(games)
        for game in games:
            locks = set(game.field_locks or [])
            candidate = None
            for provider_name, id_field in PROVIDER_ID_FIELDS:
                provider_id = getattr(game, id_field, None)
                if not provider_id:
                    continue
                provider = metadata.get_provider(provider_name)
                if provider is None:
                    continue
                try:
                    candidate = provider.fetch(str(provider_id))
                except Exception:
                    summary["errors"] += 1
                    candidate = None
                if candidate is not None:
                    break
            # Always stamp last_refreshed_at — even unsuccessful lookups
            # should reset the clock so we don't keep hammering them.
            game.last_refreshed_at = _utcnow()
            if candidate is None:
                continue
            old_cover = game.cover_url
            if _apply_candidate(game, candidate, locks=locks):
                summary["refreshed"] += 1
                if game.cover_url and game.cover_url != old_cover:
                    covers.download_cover(game.id, game.cover_url)
                events_bus.publish(
                    "metadata_refreshed",
                    game_id=game.id,
                    title=game.title,
                )
        s.commit()
    return summary


async def rescan_loop() -> None:
    from . import intervals, loop_status

    while True:
        try:
            if intervals.is_enabled("rescan"):
                started = time.time()
                summary = await asyncio.to_thread(run_rescan)
                loop_status.record_run(
                    "rescan",
                    started_at=started,
                    ok=True,
                    message=(f"refreshed {summary['refreshed']} of {summary['considered']}"),
                    detail=summary,
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            loop_status.record_run("rescan", ok=False, message=str(e))

        delay = intervals.get_interval("rescan")
        loop_status.schedule_next("rescan", time.time() + delay)
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
