"""Blocklist: releases the grab sweep won't pick again (services.blocklist)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import BlocklistEntry, Game
from ..words import tr

router = APIRouter(prefix="/api/blocklist", tags=["blocklist"])


def _session():
    with SessionLocal() as s:
        yield s


class BlocklistItem(BaseModel):
    id: int
    game_id: int
    game_title: str | None
    release_title: str
    indexer_name: str | None
    reason: str | None
    created_at: datetime


@router.get("", response_model=list[BlocklistItem])
def list_blocklist(s: Session = Depends(_session)) -> list[BlocklistItem]:
    rows = s.execute(
        select(BlocklistEntry, Game.title)
        .outerjoin(Game, Game.id == BlocklistEntry.game_id)
        .order_by(BlocklistEntry.created_at.desc(), BlocklistEntry.id.desc())
    ).all()
    return [
        BlocklistItem(
            id=e.id,
            game_id=e.game_id,
            game_title=title,
            release_title=e.release_title,
            indexer_name=e.indexer_name,
            reason=e.reason,
            created_at=e.created_at,
        )
        for e, title in rows
    ]


@router.delete("/{entry_id}", status_code=204)
def remove_from_blocklist(entry_id: int, s: Session = Depends(_session)) -> None:
    entry = s.get(BlocklistEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=tr("Not on the blocklist."))
    s.delete(entry)
    s.commit()
