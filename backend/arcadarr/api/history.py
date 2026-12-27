"""Grab event log."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Game, Grab

router = APIRouter(prefix="/api/history", tags=["history"])


def _session():
    with SessionLocal() as s:
        yield s


class HistoryItem(BaseModel):
    id: int
    game_id: int
    game_title: str | None = None
    indexer_name: str
    release_title: str
    info_hash: str | None = None
    size_bytes: int
    region: str | None = None
    revision: str | None = None
    status: str
    failure_reason: str | None = None
    created_at: datetime
    updated_at: datetime


@router.get("", response_model=list[HistoryItem])
def list_history(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    game_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    s: Session = Depends(_session),
) -> list[HistoryItem]:
    stmt = select(Grab).order_by(Grab.created_at.desc()).offset(offset).limit(limit)
    if game_id is not None:
        stmt = stmt.where(Grab.game_id == game_id)
    if status:
        stmt = stmt.where(Grab.status == status)

    rows = s.scalars(stmt).all()
    titles = {
        g.id: g.title for g in s.scalars(select(Game).where(Game.id.in_({r.game_id for r in rows}))).all()
    }
    return [
        HistoryItem(
            id=r.id,
            game_id=r.game_id,
            game_title=titles.get(r.game_id),
            indexer_name=r.indexer_name,
            release_title=r.release_title,
            info_hash=r.info_hash,
            size_bytes=r.size_bytes,
            region=r.region,
            revision=r.revision,
            status=r.status if isinstance(r.status, str) else r.status.value,
            failure_reason=r.failure_reason,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]
