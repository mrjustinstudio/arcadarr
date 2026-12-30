"""Franchises — series of related games."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Franchise, Game
from ..words import tr

router = APIRouter(prefix="/api/franchises", tags=["franchises"])


def _session():
    with SessionLocal() as s:
        yield s


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return s or "franchise"


class FranchiseIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    igdb_id: int | None = None


class FranchiseOut(BaseModel):
    id: int
    slug: str
    name: str
    igdb_id: int | None = None
    game_count: int


@router.get("", response_model=list[FranchiseOut])
def list_franchises(s: Session = Depends(_session)) -> list[FranchiseOut]:
    rows = s.scalars(select(Franchise).order_by(Franchise.name)).all()
    out = []
    for r in rows:
        count = s.scalar(select(func.count(Game.id)).where(Game.franchise_id == r.id)) or 0
        out.append(FranchiseOut(id=r.id, slug=r.slug, name=r.name, igdb_id=r.igdb_id, game_count=int(count)))
    return out


@router.post("", response_model=FranchiseOut, status_code=201)
def create_franchise(payload: FranchiseIn, s: Session = Depends(_session)) -> FranchiseOut:
    slug = _slugify(payload.name)
    if s.scalar(select(Franchise).where(Franchise.slug == slug)):
        raise HTTPException(status_code=409, detail=tr("Franchise with that name exists."))
    row = Franchise(slug=slug, name=payload.name, igdb_id=payload.igdb_id)
    s.add(row)
    s.commit()
    s.refresh(row)
    return FranchiseOut(id=row.id, slug=row.slug, name=row.name, igdb_id=row.igdb_id, game_count=0)


@router.delete("/{fid}", status_code=204)
def delete_franchise(fid: int, s: Session = Depends(_session)) -> None:
    row = s.get(Franchise, fid)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    # Null out franchise_id on member games rather than cascading.
    for g in s.scalars(select(Game).where(Game.franchise_id == fid)).all():
        g.franchise_id = None
    s.delete(row)
    s.commit()


@router.get("/{fid}/games")
def list_games(fid: int, s: Session = Depends(_session)) -> dict:
    row = s.get(Franchise, fid)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    games = s.scalars(select(Game).where(Game.franchise_id == fid).order_by(Game.title)).all()
    return {
        "franchise": {"id": row.id, "name": row.name, "slug": row.slug, "igdb_id": row.igdb_id},
        "games": [{"id": g.id, "title": g.title, "monitored": g.monitored} for g in games],
    }


def get_or_create_from_igdb(s: Session, igdb_id: int, name: str) -> Franchise:
    """Helper used by the metadata pipeline when IGDB returns a
    ``franchises`` field on a game."""
    row = s.scalar(select(Franchise).where(Franchise.igdb_id == igdb_id))
    if row is not None:
        return row
    slug = _slugify(name)
    # If the slug clashes (different IGDB id but same human-readable
    # name), append the IGDB id to stay unique.
    if s.scalar(select(Franchise).where(Franchise.slug == slug)):
        slug = f"{slug}-{igdb_id}"
    row = Franchise(slug=slug, name=name, igdb_id=igdb_id)
    s.add(row)
    s.flush()
    return row
