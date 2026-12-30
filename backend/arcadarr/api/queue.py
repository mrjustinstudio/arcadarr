"""Active downloads queue.

Combines the active client's reported torrents with the Grabs we have
on record so the UI can show "Super Mario 64 — 64% — qBittorrent".
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import download
from ..db import SessionLocal
from ..models import Game, Grab, GrabStatus
from ..words import tr

router = APIRouter(prefix="/api/queue", tags=["queue"])


def _session():
    with SessionLocal() as s:
        yield s


class QueueItem(BaseModel):
    info_hash: str | None
    name: str
    progress: float
    state: str
    save_path: str | None = None
    size_bytes: int | None = None
    eta_seconds: int | None = None
    seeders: int | None = None
    client: str
    game_id: int | None = None
    game_title: str | None = None
    grab_id: int | None = None


class QueueResponse(BaseModel):
    client: str | None
    items: list[QueueItem]


@router.get("", response_model=QueueResponse)
def list_queue(s: Session = Depends(_session)) -> QueueResponse:
    client = download.get_active_client()
    if client is None:
        return QueueResponse(client=None, items=[])
    try:
        jobs = client.list()
    except Exception as e:  # surface as 502 so the UI can show "client unreachable"
        raise HTTPException(status_code=502, detail=f"{client.name}: {e!s}") from e

    grab_by_hash: dict[str, Grab] = {}
    if jobs:
        hashes = {j.info_hash for j in jobs if j.info_hash}
        if hashes:
            rows = s.scalars(select(Grab).where(Grab.info_hash.in_(hashes))).all()
            grab_by_hash = {g.info_hash: g for g in rows if g.info_hash}

    items: list[QueueItem] = []
    for j in jobs:
        grab = grab_by_hash.get(j.info_hash) if j.info_hash else None
        game_title = None
        game_id = None
        if grab is not None:
            game = s.get(Game, grab.game_id)
            if game is not None:
                game_title = game.title
                game_id = game.id
        items.append(
            QueueItem(
                info_hash=j.info_hash,
                name=j.name,
                progress=j.progress,
                state=j.state,
                save_path=j.save_path,
                size_bytes=j.size_bytes,
                eta_seconds=j.eta_seconds,
                seeders=j.seeders,
                client=client.name,
                game_id=game_id,
                game_title=game_title,
                grab_id=grab.id if grab else None,
            )
        )
    return QueueResponse(client=client.name, items=items)


@router.delete("/{info_hash}", status_code=204)
def remove_from_queue(
    info_hash: str,
    delete_files: bool = False,
    s: Session = Depends(_session),
) -> None:
    client = download.get_active_client()
    if client is None:
        raise HTTPException(status_code=400, detail=tr("No download client configured."))
    try:
        client.remove(info_hash, delete_files=delete_files)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"{client.name}: {e!s}") from e

    grab = s.scalar(select(Grab).where(Grab.info_hash == info_hash))
    if grab is not None:
        grab.status = GrabStatus.FAILED
        grab.failure_reason = "Cancelled from queue"
        s.commit()
