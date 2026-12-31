"""B19 endpoints — Releases, companion files (saves / cheats / patches),
extra artwork.

Releases live under /api/games/{game_id}/releases.
Companions live under /api/games/{game_id}/companions.
Artwork lives under /api/games/{game_id}/artwork.

These are "extras" the schema previously didn't model. Existing UI
keeps working because Edition can still link directly to a Game
(release_id is nullable).
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import SessionLocal
from ..models import Artwork, CompanionFile, Edition, Game, Release
from ..organize import recycle
from ..services import library_folders
from ..words import tr

router = APIRouter(tags=["extras"])

COMPANION_KINDS = {"save", "savestate", "cheat", "patch", "manual", "other"}
ARTWORK_KINDS = {
    "cover_front",
    "cover_back",
    "screenshot",
    "marquee",
    "fanart",
    "title_screen",
    "logo",
    "other",
}

# Ceiling per-file. Saves are tiny, patches are tiny, but a marquee
# JPEG can be a few MB. 16 MB seems generous.
MAX_BYTES = 16 * 1024 * 1024


def _session():
    with SessionLocal() as s:
        yield s


def _safe_ext(filename: str | None, content_type: str | None) -> str:
    """Pick a safe extension. Prefer the upload's filename suffix;
    fall back to a content-type mapping; default to ``.bin``."""
    if filename:
        suffix = Path(filename).suffix.lower()
        if 1 <= len(suffix) <= 8 and re.match(r"^\.[a-z0-9]+$", suffix):
            return suffix
    ct = (content_type or "").split(";")[0].strip().lower()
    return {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "application/zip": ".zip",
        "application/octet-stream": ".bin",
        "text/plain": ".txt",
    }.get(ct, ".bin")


def _ensure_subdir(parent: str, game_id: int) -> Path:
    target = settings.data_dir / parent / str(game_id)
    target.mkdir(parents=True, exist_ok=True)
    return target


# ---------- Releases ----------


class ReleaseIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    region: str | None = None
    revision: str | None = None
    release_date: date | None = None
    notes: str | None = None


class ReleaseOut(BaseModel):
    id: int
    game_id: int
    name: str
    region: str | None = None
    revision: str | None = None
    release_date: date | None = None
    notes: str | None = None
    edition_count: int


@router.get("/api/games/{game_id}/releases", response_model=list[ReleaseOut])
def list_releases(game_id: int, s: Session = Depends(_session)) -> list[ReleaseOut]:
    if s.get(Game, game_id) is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    rows = s.scalars(select(Release).where(Release.game_id == game_id).order_by(Release.id)).all()
    out = []
    for r in rows:
        count = (
            s.scalar(
                select(__import__("sqlalchemy").func.count(Edition.id)).where(Edition.release_id == r.id)
            )
            or 0
        )
        out.append(
            ReleaseOut(
                id=r.id,
                game_id=r.game_id,
                name=r.name,
                region=r.region,
                revision=r.revision,
                release_date=r.release_date,
                notes=r.notes,
                edition_count=int(count),
            )
        )
    return out


@router.post("/api/games/{game_id}/releases", response_model=ReleaseOut, status_code=201)
def create_release(game_id: int, payload: ReleaseIn, s: Session = Depends(_session)) -> ReleaseOut:
    if s.get(Game, game_id) is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    row = Release(game_id=game_id, **payload.model_dump())
    s.add(row)
    s.commit()
    s.refresh(row)
    return ReleaseOut(
        id=row.id,
        game_id=row.game_id,
        name=row.name,
        region=row.region,
        revision=row.revision,
        release_date=row.release_date,
        notes=row.notes,
        edition_count=0,
    )


@router.delete("/api/releases/{release_id}", status_code=204)
def delete_release(release_id: int, s: Session = Depends(_session)) -> None:
    row = s.get(Release, release_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    # Detach editions before deleting; we don't want to cascade-delete ROMs.
    for e in s.scalars(select(Edition).where(Edition.release_id == release_id)).all():
        e.release_id = None
    s.delete(row)
    s.commit()


class EditionAssign(BaseModel):
    release_id: int | None = None


@router.post("/api/editions/{edition_id}/assign-release")
def assign_edition_release(edition_id: int, payload: EditionAssign, s: Session = Depends(_session)) -> dict:
    e = s.get(Edition, edition_id)
    if e is None:
        raise HTTPException(status_code=404, detail=tr("Edition not found"))
    if payload.release_id is not None:
        rel = s.get(Release, payload.release_id)
        if rel is None or rel.game_id != e.game_id:
            raise HTTPException(
                status_code=400,
                detail=tr("Release does not belong to this edition's game."),
            )
    e.release_id = payload.release_id
    s.commit()
    return {"edition_id": e.id, "release_id": e.release_id}


# ---------- Companion files ----------


class CompanionOut(BaseModel):
    id: int
    game_id: int
    edition_id: int | None = None
    kind: str
    name: str
    file_size: int
    content_type: str | None = None
    notes: str | None = None
    created_at: datetime


@router.get("/api/games/{game_id}/companions", response_model=list[CompanionOut])
def list_companions(game_id: int, s: Session = Depends(_session)) -> list[CompanionOut]:
    if s.get(Game, game_id) is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    rows = s.scalars(
        select(CompanionFile)
        .where(CompanionFile.game_id == game_id)
        .order_by(CompanionFile.created_at.desc())
    ).all()
    return [CompanionOut.model_validate(r, from_attributes=True) for r in rows]


# The file's own limit (MAX_BYTES) answers first, in its own words.
@router.post(
    "/api/games/{game_id}/companions",
    response_model=CompanionOut,
    status_code=201,
    max_body_size=MAX_BYTES + 1024 * 1024,
)
async def upload_companion(
    game_id: int,
    kind: Literal["save", "savestate", "cheat", "patch", "manual", "other"],
    file: UploadFile = File(...),
    edition_id: int | None = None,
    notes: str | None = None,
    s: Session = Depends(_session),
) -> CompanionOut:
    if s.get(Game, game_id) is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    # An edition of this game, or none: a made-up id was saved as it was
    # (and Postgres, which checks the link, refuses it).
    if edition_id is not None:
        edition = s.get(Edition, edition_id)
        if edition is None or edition.game_id != game_id:
            raise HTTPException(status_code=404, detail=tr("This game has no such copy."))
    body = await file.read(MAX_BYTES + 1)
    if not body:
        raise HTTPException(status_code=400, detail=tr("Empty file."))
    if len(body) > MAX_BYTES:
        raise HTTPException(
            status_code=400, detail=tr("File exceeds {MAX_BYTES} bytes.", MAX_BYTES=MAX_BYTES)
        )

    target_dir = _ensure_subdir("companions", game_id)
    row = CompanionFile(
        game_id=game_id,
        edition_id=edition_id,
        kind=kind,
        name=(file.filename or "companion")[:255],  # the column holds 255
        file_path="",  # placeholder; set after we have an id
        file_size=len(body),
        content_type=file.content_type,
        notes=notes,
    )
    s.add(row)
    s.flush()
    target = target_dir / f"{row.id}{_safe_ext(file.filename, file.content_type)}"
    target.write_bytes(body)
    row.file_path = str(target)
    s.commit()
    s.refresh(row)
    return CompanionOut.model_validate(row, from_attributes=True)


@router.get("/api/companions/{companion_id}/download")
def download_companion(companion_id: int, s: Session = Depends(_session)) -> FileResponse:
    row = s.get(CompanionFile, companion_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    path = Path(row.file_path)
    if not path.exists():
        raise HTTPException(status_code=410, detail=tr("File missing on disk."))
    return FileResponse(
        path,
        media_type=row.content_type or "application/octet-stream",
        filename=row.name,
    )


@router.delete("/api/companions/{companion_id}", status_code=204)
def delete_companion(companion_id: int, s: Session = Depends(_session)) -> None:
    row = s.get(CompanionFile, companion_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    ro = library_folders.read_only_path(s, row.file_path)
    if ro is not None:
        raise HTTPException(
            status_code=409,
            detail=tr("This file is in the read-only library folder “{name}”, so it stays.", name=ro.name),
        )
    # To the recycle bin when one is set, like every other removed file;
    # deleted otherwise. Only this file: a .cue or .m3u companion never
    # takes the discs it lists with it.
    try:
        recycle.remove(row.file_path, f"companion file removed: {row.name}", with_listed=False)
    except recycle.ReadOnlyFolder as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except OSError as e:
        raise HTTPException(status_code=500, detail=tr("Couldn't remove the file: {e}", e=e)) from e
    s.delete(row)
    s.commit()


# ---------- Artwork ----------


class ArtworkOut(BaseModel):
    id: int
    game_id: int
    kind: str
    file_size: int
    content_type: str | None = None
    source_url: str | None = None
    created_at: datetime


@router.get("/api/games/{game_id}/artwork", response_model=list[ArtworkOut])
def list_artwork(game_id: int, s: Session = Depends(_session)) -> list[ArtworkOut]:
    if s.get(Game, game_id) is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    rows = s.scalars(
        select(Artwork).where(Artwork.game_id == game_id).order_by(Artwork.created_at.desc())
    ).all()
    return [ArtworkOut.model_validate(r, from_attributes=True) for r in rows]


@router.post(
    "/api/games/{game_id}/artwork",
    response_model=ArtworkOut,
    status_code=201,
    max_body_size=MAX_BYTES + 1024 * 1024,
)
async def upload_artwork(
    game_id: int,
    kind: Literal[
        "cover_front",
        "cover_back",
        "screenshot",
        "marquee",
        "fanart",
        "title_screen",
        "logo",
        "other",
    ],
    file: UploadFile = File(...),
    s: Session = Depends(_session),
) -> ArtworkOut:
    if s.get(Game, game_id) is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    body = await file.read()
    if not body:
        raise HTTPException(status_code=400, detail=tr("Empty file."))
    if len(body) > MAX_BYTES:
        raise HTTPException(
            status_code=400, detail=tr("File exceeds {MAX_BYTES} bytes.", MAX_BYTES=MAX_BYTES)
        )
    ct = (file.content_type or "").split(";")[0].strip().lower()
    if not ct.startswith("image/"):
        raise HTTPException(
            status_code=400,
            detail=tr("Artwork uploads must be images."),
        )

    target_dir = _ensure_subdir("artwork", game_id)
    row = Artwork(
        game_id=game_id,
        kind=kind,
        file_path="",
        file_size=len(body),
        content_type=file.content_type,
    )
    s.add(row)
    s.flush()
    target = target_dir / f"{row.id}{_safe_ext(file.filename, file.content_type)}"
    target.write_bytes(body)
    row.file_path = str(target)
    s.commit()
    s.refresh(row)
    return ArtworkOut.model_validate(row, from_attributes=True)


@router.get("/api/artwork/{artwork_id}")
def serve_artwork(artwork_id: int, s: Session = Depends(_session)) -> FileResponse:
    row = s.get(Artwork, artwork_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    path = Path(row.file_path)
    if not path.exists():
        raise HTTPException(status_code=410, detail=tr("File missing on disk."))
    return FileResponse(path, media_type=row.content_type or "image/jpeg")


@router.delete("/api/artwork/{artwork_id}", status_code=204)
def delete_artwork(artwork_id: int, s: Session = Depends(_session)) -> None:
    row = s.get(Artwork, artwork_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    ro = library_folders.read_only_path(s, row.file_path)
    if ro is not None:
        raise HTTPException(
            status_code=409,
            detail=tr("This file is in the read-only library folder “{name}”, so it stays.", name=ro.name),
        )
    try:
        os.unlink(row.file_path)
    except OSError:
        pass
    s.delete(row)
    s.commit()
