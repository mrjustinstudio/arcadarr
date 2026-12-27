"""Wanted list — monitored games that don't have an owned edition yet.

A game is "wanted" when it's monitored AND has no Edition. This is
slightly stricter than ``Game.status == WANTED`` since status will go
through ``GRABBING``/``DOWNLOADING`` states once auto-grab lands.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Edition, Game
from .schemas import GameOut

router = APIRouter(prefix="/api/wanted", tags=["wanted"])


def _session():
    with SessionLocal() as s:
        yield s


@router.get("", response_model=list[GameOut])
def list_wanted(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    s: Session = Depends(_session),
) -> list[GameOut]:
    has_edition = select(Edition.game_id).distinct().subquery()
    stmt = (
        select(Game)
        .where(Game.monitored.is_(True))
        .where(Game.id.not_in(select(has_edition.c.game_id)))
        .order_by(Game.title)
        .offset(offset)
        .limit(limit)
    )
    return [GameOut.model_validate(g) for g in s.scalars(stmt).all()]
