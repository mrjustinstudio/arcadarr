"""Global search — looks across the library and all configured metadata
providers, returns combined results so the topbar search box can offer
both "go to existing game" and "add this candidate" affordances."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import metadata as md
from ..db import SessionLocal
from ..models import Game
from ..services import library_match
from .schemas import GameCandidateOut, GameOut, SearchResults

router = APIRouter(prefix="/api/search", tags=["search"])


def _session():
    with SessionLocal() as s:
        yield s


@router.get("", response_model=SearchResults)
def search(
    q: str = Query(min_length=1, description="Search term"),
    platform: str | None = Query(default=None, description="Platform slug filter"),
    include_metadata: bool = Query(default=True),
    limit: int = Query(default=10, ge=1, le=50),
    s: Session = Depends(_session),
) -> SearchResults:
    library_stmt = (
        select(Game).where(func.lower(Game.title).like(f"%{q.lower()}%")).order_by(Game.title).limit(limit)
    )
    library = [GameOut.model_validate(g) for g in s.scalars(library_stmt).all()]

    candidates: list[GameCandidateOut] = []
    if include_metadata:
        for c in md.search_metadata(q, platform_slug=platform)[:limit]:
            out = GameCandidateOut(
                provider=c.provider,
                provider_id=c.provider_id,
                title=c.title,
                platform_slug=c.platform_slug,
                cover_url=c.cover_url,
                description=c.description,
                developer=c.developer,
                publisher=c.publisher,
                release_date=c.release_date,
                score=c.score,
            )
            # Mark candidates the library already has, so callers (the
            # topbar, Requestarr) can tell "go to it" from "add it".
            library_match.annotate(s, out)
            candidates.append(out)

    return SearchResults(library=library, candidates=candidates)
