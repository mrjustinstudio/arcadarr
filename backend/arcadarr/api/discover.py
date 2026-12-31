"""Discover — surface candidates the discovery loop has flagged.

GET  /api/discover               list (excludes dismissed by default)
POST /api/discover/{id}/dismiss  hide forever
POST /api/discover/{id}/add      promote to a Game (uses metadata
                                 provider lookup, same as /api/games)
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import MAX_TITLE, DiscoveredCandidate, Game, Platform, title_fits
from ..services import covers
from ..words import tr

router = APIRouter(prefix="/api/discover", tags=["discover"])


def _session():
    with SessionLocal() as s:
        yield s


class DiscoverItem(BaseModel):
    id: int
    provider: str
    provider_id: str
    title: str
    platform_slug: str | None = None
    cover_url: str | None = None
    description: str | None = None
    release_date: str | None = None
    dismissed: bool
    added_game_id: int | None = None
    first_seen_at: datetime
    last_seen_at: datetime


def _to_item(row: DiscoveredCandidate) -> DiscoverItem:
    return DiscoverItem(
        id=row.id,
        provider=row.provider,
        provider_id=row.provider_id,
        title=row.title,
        platform_slug=row.platform_slug,
        cover_url=row.cover_url,
        description=row.description,
        release_date=row.release_date,
        dismissed=row.dismissed,
        added_game_id=row.added_game_id,
        first_seen_at=row.first_seen_at,
        last_seen_at=row.last_seen_at,
    )


@router.get("", response_model=list[DiscoverItem])
def list_discoveries(
    include_dismissed: bool = Query(default=False),
    include_added: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=1000),
    s: Session = Depends(_session),
) -> list[DiscoverItem]:
    stmt = select(DiscoveredCandidate)
    if not include_dismissed:
        stmt = stmt.where(DiscoveredCandidate.dismissed.is_(False))
    if not include_added:
        stmt = stmt.where(DiscoveredCandidate.added_game_id.is_(None))
    stmt = stmt.order_by(DiscoveredCandidate.last_seen_at.desc()).limit(limit)
    return [_to_item(row) for row in s.scalars(stmt).all()]


@router.post("/{discover_id}/dismiss", response_model=DiscoverItem)
def dismiss(discover_id: int, s: Session = Depends(_session)) -> DiscoverItem:
    row = s.get(DiscoveredCandidate, discover_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    row.dismissed = True
    s.commit()
    s.refresh(row)
    return _to_item(row)


@router.post("/{discover_id}/restore", response_model=DiscoverItem)
def restore(discover_id: int, s: Session = Depends(_session)) -> DiscoverItem:
    row = s.get(DiscoveredCandidate, discover_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    row.dismissed = False
    s.commit()
    s.refresh(row)
    return _to_item(row)


@router.post("/{discover_id}/add", response_model=DiscoverItem)
def add_to_library(
    discover_id: int,
    background: BackgroundTasks,
    s: Session = Depends(_session),
) -> DiscoverItem:
    """Create a Game from the discovered candidate. Re-fetches metadata
    via the provider so the row is fresh; falls back to whatever the
    discovery row stored if the provider is unreachable."""
    row = s.get(DiscoveredCandidate, discover_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    if row.added_game_id is not None:
        return _to_item(row)
    if not row.platform_slug:
        raise HTTPException(
            status_code=400,
            detail=tr("Discovery has no platform_slug — pick the platform manually via search."),
        )

    platform = s.scalar(select(Platform).where(Platform.slug == row.platform_slug))
    if platform is None:
        raise HTTPException(
            status_code=400, detail=tr("Unknown platform: {platform_slug}", platform_slug=row.platform_slug)
        )

    if not title_fits(row.title):
        raise HTTPException(
            status_code=422, detail=tr("A game's title can be at most {n} characters.", n=MAX_TITLE)
        )

    # Try a fresh fetch first; fall back to the stored discovery fields.
    fresh_fields = {
        "cover_url": row.cover_url,
        "description": row.description,
    }
    try:
        from .. import metadata as md

        provider = md.get_provider(row.provider)
        if provider is not None:
            candidate = provider.fetch(row.provider_id)
            if candidate is not None:
                fresh_fields = {
                    "cover_url": candidate.cover_url or row.cover_url,
                    "description": candidate.description or row.description,
                    "developer": candidate.developer,
                    "publisher": candidate.publisher,
                }
    except Exception:
        # Provider unreachable; keep the stored fields.
        pass

    provider_id_int = None
    try:
        provider_id_int = int(row.provider_id)
    except (TypeError, ValueError):
        pass

    game = Game(
        title=row.title,
        slug=_slugify(row.title),
        platform_id=platform.id,
        monitored=True,
        igdb_id=provider_id_int if row.provider == "igdb" else None,
        thegamesdb_id=provider_id_int if row.provider == "thegamesdb" else None,
        mobygames_id=provider_id_int if row.provider == "mobygames" else None,
        screenscraper_id=provider_id_int if row.provider == "screenscraper" else None,
        **fresh_fields,
    )
    s.add(game)
    s.flush()
    row.added_game_id = game.id
    s.commit()
    s.refresh(row)

    if game.cover_url:
        background.add_task(covers.download_cover, game.id, game.cover_url)
    return _to_item(row)


def _slugify(value: str) -> str:
    import re

    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "game"
