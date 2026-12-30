"""Collections — operator-curated groupings spanning platforms."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Collection, Game, collection_game
from ..words import tr
from .schemas import refuse_null

router = APIRouter(prefix="/api/collections", tags=["collections"])


def _session():
    with SessionLocal() as s:
        yield s


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return s or "collection"


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None


class CollectionPatch(BaseModel):
    name: str | None = Field(default=None, max_length=128)
    description: str | None = Field(default=None, max_length=100_000)

    _not_null = field_validator("name")(refuse_null)


class CollectionOut(BaseModel):
    id: int
    slug: str
    name: str
    description: str | None = None
    game_count: int


@router.get("", response_model=list[CollectionOut])
def list_collections(s: Session = Depends(_session)) -> list[CollectionOut]:
    rows = s.scalars(select(Collection).order_by(Collection.name)).all()
    out = []
    for r in rows:
        count = (
            s.scalar(
                select(collection_game.c.game_id)
                .where(collection_game.c.collection_id == r.id)
                .with_only_columns(__import__("sqlalchemy").func.count())
            )
            or 0
        )
        out.append(
            CollectionOut(
                id=r.id,
                slug=r.slug,
                name=r.name,
                description=r.description,
                game_count=int(count),
            )
        )
    return out


@router.post("", response_model=CollectionOut, status_code=201)
def create_collection(payload: CollectionIn, s: Session = Depends(_session)) -> CollectionOut:
    slug = _slugify(payload.name)
    if s.scalar(select(Collection).where(Collection.slug == slug)):
        raise HTTPException(status_code=409, detail=tr("A collection with that name exists."))
    row = Collection(slug=slug, name=payload.name, description=payload.description)
    s.add(row)
    s.commit()
    s.refresh(row)
    return CollectionOut(id=row.id, slug=row.slug, name=row.name, description=row.description, game_count=0)


@router.patch("/{cid}", response_model=CollectionOut)
def patch_collection(cid: int, payload: CollectionPatch, s: Session = Depends(_session)) -> CollectionOut:
    row = s.get(Collection, cid)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        row.name = data["name"]
        row.slug = _slugify(data["name"])
    if "description" in data:
        row.description = data["description"]
    s.commit()
    s.refresh(row)
    count = (
        s.scalar(
            select(collection_game.c.game_id)
            .where(collection_game.c.collection_id == row.id)
            .with_only_columns(__import__("sqlalchemy").func.count())
        )
        or 0
    )
    return CollectionOut(
        id=row.id, slug=row.slug, name=row.name, description=row.description, game_count=int(count)
    )


@router.delete("/{cid}", status_code=204)
def delete_collection(cid: int, s: Session = Depends(_session)) -> None:
    row = s.get(Collection, cid)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    s.delete(row)
    s.commit()


@router.get("/{cid}/games")
def list_games(cid: int, s: Session = Depends(_session)) -> dict:
    row = s.get(Collection, cid)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    game_ids = [
        gid
        for (gid,) in s.execute(
            select(collection_game.c.game_id).where(collection_game.c.collection_id == cid)
        ).all()
    ]
    members = select(collection_game.c.game_id).where(collection_game.c.collection_id == cid)
    games = s.scalars(select(Game).where(Game.id.in_(members))).all() if game_ids else []
    return {
        "collection": {"id": row.id, "slug": row.slug, "name": row.name},
        "games": [
            {
                "id": g.id,
                "title": g.title,
                "platform_id": g.platform_id,
                "monitored": g.monitored,
                "cover_url": g.cover_url,
            }
            for g in games
        ],
    }


class GameMembership(BaseModel):
    game_ids: list[int]


# The ids of a whole big library.
@router.post("/{cid}/games", max_body_size=8 * 1024 * 1024)
def add_games(cid: int, payload: GameMembership, s: Session = Depends(_session)) -> dict:
    row = s.get(Collection, cid)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    existing = {
        gid
        for (gid,) in s.execute(
            select(collection_game.c.game_id).where(collection_game.c.collection_id == cid)
        ).all()
    }
    to_add = [g for g in payload.game_ids if g not in existing]
    for gid in to_add:
        if s.get(Game, gid) is None:
            continue
        s.execute(insert(collection_game).values(collection_id=cid, game_id=gid))
    s.commit()
    return {"added": to_add}


@router.delete("/{cid}/games/{game_id}", status_code=204)
def remove_game(cid: int, game_id: int, s: Session = Depends(_session)) -> None:
    s.execute(
        collection_game.delete()
        .where(collection_game.c.collection_id == cid)
        .where(collection_game.c.game_id == game_id)
    )
    s.commit()


class MonitorPayload(BaseModel):
    monitored: bool


@router.post("/{cid}/monitor")
def set_monitor(cid: int, payload: MonitorPayload, s: Session = Depends(_session)) -> dict:
    """Toggle the monitored flag on every member game in one shot."""
    game_ids = [
        gid
        for (gid,) in s.execute(
            select(collection_game.c.game_id).where(collection_game.c.collection_id == cid)
        ).all()
    ]
    if not game_ids:
        return {"affected": 0}
    members = select(collection_game.c.game_id).where(collection_game.c.collection_id == cid)
    rows = s.scalars(select(Game).where(Game.id.in_(members))).all()
    for r in rows:
        r.monitored = payload.monitored
    s.commit()
    return {"affected": len(rows)}
