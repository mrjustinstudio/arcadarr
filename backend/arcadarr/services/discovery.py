"""Discovery loop — surfaces metadata candidates not yet in the library.

For every platform that has at least one monitored game, we ask each
configured metadata provider for matches against a pool of "what's
recent on this platform" queries. Anything that comes back whose
title we don't already have on that platform is announced via:

- a ``discovered`` notification (channels can subscribe / suppress)
- a ``discovered`` event on the WebSocket bus (UI can react live)

We deliberately don't auto-add discoveries to the library; the
operator decides via the topbar search → "Add" flow.

Defaults: 6h interval, off until the operator turns it on. The
configured providers' search method is the only network surface used,
so a provider whose key isn't set is silently skipped.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterable

from sqlalchemy import select

from .. import metadata
from ..db import SessionLocal
from ..models import DiscoveredCandidate, Game, Platform, _utcnow
from . import events as events_bus
from . import notifications as notify_service

# Pool of cheap discovery queries. We rotate through these across runs
# rather than sending dozens of requests in one tick — providers
# generally reward fewer, smaller queries.
DISCOVERY_QUERIES: tuple[str, ...] = (
    "remaster",
    "remake",
    "anniversary",
    "complete edition",
    "deluxe",
    "definitive",
)


def _platforms_with_monitored_games(s) -> list[Platform]:
    """Enabled platforms with at least one monitored game in the
    library. ``Platform.enabled`` is nullable; NULL is treated as
    enabled for backward-compat with pre-v0.7 installs."""
    from sqlalchemy import or_

    platform_ids = (
        s.execute(
            select(Platform.id)
            .join(Game, Game.platform_id == Platform.id)
            .where(Game.monitored.is_(True))
            .where(or_(Platform.enabled.is_(True), Platform.enabled.is_(None)))
            .distinct()
        )
        .scalars()
        .all()
    )
    return s.scalars(select(Platform).where(Platform.id.in_(list(platform_ids)))).all()


def _existing_titles(s, platform_id: int) -> set[str]:
    rows = s.scalars(select(Game.title).where(Game.platform_id == platform_id)).all()
    return {t.casefold() for t in rows}


def run_discovery(*, max_per_platform: int = 5, query: str | None = None) -> dict:
    """One-shot discovery sweep. Returns ``{platforms, candidates_seen,
    discoveries}``. Caller decides scheduling."""
    summary = {"platforms": 0, "candidates_seen": 0, "discoveries": 0}
    providers = metadata.configured_providers()
    if not providers:
        return summary

    # Default to a different query each tick so we don't keep hitting
    # the same one. ``query=None`` rotates through DISCOVERY_QUERIES.
    if query is None:
        query = DISCOVERY_QUERIES[int(time.time() // 3600) % len(DISCOVERY_QUERIES)]

    with SessionLocal() as s:
        platforms = _platforms_with_monitored_games(s)
        for platform in platforms:
            summary["platforms"] += 1
            existing = _existing_titles(s, platform.id)
            new_titles = []
            for provider in providers:
                try:
                    candidates = provider.search(query, platform.slug)
                except Exception:
                    continue
                for c in candidates:
                    summary["candidates_seen"] += 1
                    if c.title.casefold() in existing:
                        continue
                    if c.platform_slug and c.platform_slug != platform.slug:
                        continue
                    new_titles.append(c)
                    if len(new_titles) >= max_per_platform:
                        break
                if len(new_titles) >= max_per_platform:
                    break

            for c in new_titles:
                summary["discoveries"] += 1
                _upsert_discovery(s, c, platform.slug)
                notify_service.emit(
                    "discovered",
                    title=c.title,
                    platform=platform.slug,
                    provider=c.provider,
                )
                events_bus.publish(
                    "discovered",
                    title=c.title,
                    platform=platform.slug,
                    provider=c.provider,
                    provider_id=c.provider_id,
                )
        s.commit()

    return summary


def _upsert_discovery(s, candidate, platform_slug: str) -> DiscoveredCandidate:
    """Insert or refresh a row keyed on (provider, provider_id). If the
    row already exists we just stamp last_seen_at + clear ``dismissed``
    so the operator sees it again on the next pass."""
    existing = s.scalar(
        select(DiscoveredCandidate)
        .where(DiscoveredCandidate.provider == candidate.provider)
        .where(DiscoveredCandidate.provider_id == str(candidate.provider_id))
    )
    if existing is not None:
        existing.last_seen_at = _utcnow()
        # Don't un-dismiss — operator's choice stands. Update content
        # in case the provider revised the cover/description.
        existing.title = candidate.title
        existing.platform_slug = platform_slug
        existing.cover_url = candidate.cover_url
        existing.description = candidate.description
        existing.release_date = candidate.release_date
        return existing
    row = DiscoveredCandidate(
        provider=candidate.provider,
        provider_id=str(candidate.provider_id),
        title=candidate.title,
        platform_slug=platform_slug,
        cover_url=candidate.cover_url,
        description=candidate.description,
        release_date=candidate.release_date,
    )
    s.add(row)
    return row


async def discovery_loop() -> None:
    from . import intervals, loop_status

    while True:
        try:
            if intervals.is_enabled("discovery"):
                started = time.time()
                summary = await asyncio.to_thread(run_discovery)
                loop_status.record_run(
                    "discovery",
                    started_at=started,
                    ok=True,
                    message=(f"{summary['discoveries']} new across {summary['platforms']} platforms"),
                    detail=summary,
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            loop_status.record_run("discovery", ok=False, message=str(e))

        delay = intervals.get_interval("discovery")
        loop_status.schedule_next("discovery", time.time() + delay)
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise


def _ensure_iterable(items: Iterable | None):  # pragma: no cover (helper, kept for parity)
    return items or ()
