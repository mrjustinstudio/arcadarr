"""Games CRUD + per-game actions.

Currently supports manual add (by metadata candidate or by raw title +
platform), patch monitor / cover / metadata locks, and delete. Auto-grab
and search-by-game come in later batches.
"""

from __future__ import annotations

import errno
import logging
import os
import re
from pathlib import Path
from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db import SessionLocal
from ..models import MAX_TITLE, CompanionFile, Game, GameStatus, Grab, GrabStatus, Platform, title_fits
from ..organize import recycle
from ..services import blocklist, covers, game_status, library_folders, local_media
from ..words import keep, tr
from .schemas import GameCreate, GameDetail, GameOut, GamePatch, LibraryFolderRef

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/games", tags=["games"])


def _session():
    with SessionLocal() as s:
        yield s


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return s or "game"


def _resolve_platform(s: Session, slug: str | None, platform_id: int | None = None) -> Platform:
    if platform_id is not None:
        p = s.get(Platform, platform_id)
    elif slug:
        p = s.scalar(select(Platform).where(Platform.slug == slug))
    else:
        p = None
    if p is None:
        raise HTTPException(status_code=400, detail=tr("Unknown platform"))
    return p


@router.get("", response_model=list[GameOut])
def list_games(
    response: Response,
    platform: str | None = Query(default=None, description="Platform slug filter"),
    status: GameStatus | None = Query(default=None),
    monitored: bool | None = Query(default=None),
    multi_disc: bool | None = Query(default=None, description="Games with (true) or without several discs"),
    q: str | None = Query(default=None, description="Title contains (case-insensitive)"),
    sort: Literal["title", "added", "released", "rating", "system"] = Query(
        default="title",
        description="title (A-Z), added / released (newest first), rating (highest), system",
    ),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    s: Session = Depends(_session),
) -> list[GameOut]:
    base = select(Game)
    if platform:
        base = base.join(Platform).where(Platform.slug == platform)
    if status is not None:
        base = base.where(Game.status == status)
    if monitored is not None:
        base = base.where(Game.monitored == monitored)
    if multi_disc is not None:
        base = base.where(Game.disc_count.is_not(None) if multi_disc else Game.disc_count.is_(None))
    if q:
        base = base.where(func.lower(Game.title).like(f"%{q.lower()}%"))

    total = s.scalar(select(func.count()).select_from(base.subquery())) or 0
    response.headers["X-Total-Count"] = str(total)

    if sort == "added":
        order = (Game.added_at.desc(), Game.id.desc())
    elif sort == "released":
        order = (Game.release_date.is_(None), Game.release_date.desc(), func.lower(Game.title))
    elif sort == "rating":
        order = (Game.rating.is_(None), Game.rating.desc(), func.lower(Game.title))
    elif sort == "system":
        if not platform:
            base = base.join(Platform)
        order = (Platform.name, func.lower(Game.title))
    else:
        order = (func.lower(Game.title), Game.id)
    stmt = base.order_by(*order).offset(offset).limit(limit)
    return [GameOut.model_validate(g) for g in s.scalars(stmt).all()]


@router.get("/{game_id}", response_model=GameDetail)
def get_game(game_id: int, s: Session = Depends(_session)) -> GameDetail:
    stmt = (
        select(Game)
        .options(
            selectinload(Game.platform),
            selectinload(Game.editions),
            selectinload(Game.grabs),
        )
        .where(Game.id == game_id)
    )
    g = s.scalar(stmt)
    if g is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    return _detail(s, g)


def _detail(s: Session, g: Game) -> GameDetail:
    out = GameDetail.model_validate(g)
    f = library_folders.target_for(s, g)
    out.library_folder = LibraryFolderRef(id=f.id, name=f.name)
    return out


def _check_folder(s: Session, folder_id: int | None) -> None:
    try:
        library_folders.check_choice(s, folder_id)
    except library_folders.FolderError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("", response_model=GameDetail, status_code=201)
def create_game(
    payload: GameCreate,
    background: BackgroundTasks,
    s: Session = Depends(_session),
) -> GameDetail:
    title: str | None = payload.title
    platform_slug: str | None = payload.platform_slug
    candidate_fields: dict = {}

    if payload.provider and payload.provider_id:
        from ..metadata import get_provider

        provider = get_provider(payload.provider)
        if provider is None:
            raise HTTPException(
                status_code=400,
                detail=tr("Provider '{provider}' is not configured", provider=payload.provider),
            )
        candidate = provider.fetch(payload.provider_id)
        if candidate is None:
            raise HTTPException(status_code=404, detail=tr("Candidate not found at provider"))
        title = title or candidate.title
        platform_slug = platform_slug or candidate.platform_slug
        candidate_fields = {
            "cover_url": candidate.cover_url,
            "description": candidate.description,
            "developer": candidate.developer,
            "publisher": candidate.publisher,
        }

    if title and not title_fits(title):
        raise HTTPException(
            status_code=422,
            detail=tr("A game's title can be at most {n} characters.", n=MAX_TITLE),
        )
    if not title or not platform_slug:
        raise HTTPException(
            status_code=400,
            detail=tr("title and platform_slug are required (directly or via metadata candidate)"),
        )

    platform = _resolve_platform(s, platform_slug)
    _check_folder(s, payload.library_folder_id)

    existing = s.scalar(select(Game).where(Game.platform_id == platform.id, Game.title == title))
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=tr("Game already in library (id={id})", id=existing.id),
        )

    provider_id_int = None
    if payload.provider_id:
        try:
            provider_id_int = int(payload.provider_id)
        except (ValueError, TypeError):
            provider_id_int = None

    game = Game(
        title=title,
        slug=_slugify(title),
        platform_id=platform.id,
        monitored=payload.monitored,
        status=GameStatus.WANTED,
        igdb_id=provider_id_int if payload.provider == "igdb" else None,
        thegamesdb_id=provider_id_int if payload.provider == "thegamesdb" else None,
        mobygames_id=provider_id_int if payload.provider == "mobygames" else None,
        screenscraper_id=provider_id_int if payload.provider == "screenscraper" else None,
        library_folder_id=payload.library_folder_id,
        **candidate_fields,
    )
    s.add(game)
    s.commit()
    s.refresh(game)

    # Kick off cover-art download in the background so the response
    # doesn't wait on it. The handler returns immediately with the
    # remote cover_url; once the local file lands, /cover serves it.
    if game.cover_url:
        background.add_task(covers.download_cover, game.id, game.cover_url)

    # Eager-load relationships for the detail response.
    detail = s.scalar(
        select(Game)
        .options(
            selectinload(Game.platform),
            selectinload(Game.editions),
            selectinload(Game.grabs),
        )
        .where(Game.id == game.id)
    )
    return _detail(s, detail)


@router.patch("/{game_id}", response_model=GameOut)
def patch_game(game_id: int, payload: GamePatch, s: Session = Depends(_session)) -> GameOut:
    g = s.get(Game, game_id)
    if g is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    data = payload.model_dump(exclude_unset=True)
    if "library_folder_id" in data:
        _check_folder(s, data["library_folder_id"])
    locks = set(g.field_locks or [])
    for field, value in data.items():
        if field == "field_locks":
            g.field_locks = list(value or [])
            continue
        if field in locks:
            # Locked fields can only be cleared by removing the lock.
            continue
        setattr(g, field, value)
    s.commit()
    s.refresh(g)
    return GameOut.model_validate(g)


@router.delete("/{game_id}", status_code=204)
def delete_game(game_id: int, s: Session = Depends(_session)) -> None:
    g = s.get(Game, game_id)
    if g is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    covers.remove_cover(game_id)
    s.delete(g)
    s.commit()


@router.get("/{game_id}/cover")
def get_cover(game_id: int) -> Response:
    """Serve the locally-cached cover. Returns 302 to the remote
    ``cover_url`` while the download is still in flight, and 404 when
    no cover is configured at all.

    A page of game cards asks for dozens at once, so the game is read in a
    session of its own that is closed before the picture is sent: a cover
    never holds a database connection (see ``db.get_engine``)."""
    with SessionLocal() as s:
        row = s.execute(select(Game.local_cover_path, Game.cover_url).where(Game.id == game_id)).first()
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    local_cover_path, cover_url = row
    local = covers.existing_cover(game_id)
    if local is not None:
        return FileResponse(local, media_type=_media_type_for(local))
    esde = local_media.safe_cover(local_cover_path)
    if esde is not None:
        return FileResponse(
            esde, media_type=_media_type_for(esde), headers={"Cache-Control": "private, max-age=86400"}
        )
    if cover_url:
        # Not saved here yet: through the cover proxy, so the page still loads
        # pictures only from Arcadarr (img-src 'self').
        from urllib.parse import quote

        from fastapi.responses import RedirectResponse

        from .. import url_base

        return RedirectResponse(
            f"{url_base.ACTIVE}/api/covers?url={quote(cover_url, safe='')}", status_code=302
        )
    raise HTTPException(status_code=404, detail=tr("No cover available"))


@router.get("/{game_id}/screenshot")
def get_screenshot(game_id: int) -> Response:
    """A title screen or screenshot from ES-DE's media folder, for a game
    without box art. Separate from ``/cover`` so nothing takes it for the
    box. Reads the game like :func:`get_cover`."""
    with SessionLocal() as s:
        path = s.scalar(select(Game.screenshot_path).where(Game.id == game_id))
    shot = local_media.safe_screenshot(path)
    if shot is None:
        raise HTTPException(status_code=404, detail=tr("No screenshot available"))
    return FileResponse(
        shot, media_type=_media_type_for(shot), headers={"Cache-Control": "private, max-age=86400"}
    )


# The cover's own limit (covers.MAX_BYTES) answers first, in its own words.
@router.post("/{game_id}/cover", response_model=GameOut, max_body_size=covers.MAX_BYTES + 1024 * 1024)
async def upload_cover(
    game_id: int,
    file: UploadFile = File(...),
    s: Session = Depends(_session),
) -> GameOut:
    g = s.get(Game, game_id)
    if g is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    content = await file.read()
    saved = covers.save_uploaded_cover(game_id, content, file.content_type)
    if saved is None:
        raise HTTPException(
            status_code=400,
            detail=tr("Cover must be JPEG / PNG / WEBP / GIF and under 8 MB."),
        )
    # Mark the cover_url so dashboards know we have one even if they
    # haven't probed /cover yet.
    g.cover_url = f"/api/games/{game_id}/cover"
    s.commit()
    s.refresh(g)
    return GameOut.model_validate(g)


class BulkRequest(BaseModel):
    ids: list[int]
    action: Literal["monitor", "unmonitor", "delete"]


class BulkResult(BaseModel):
    affected: int
    ids: list[int]


# The ids of a whole big library.
@router.post("/bulk", response_model=BulkResult, max_body_size=8 * 1024 * 1024)
def bulk_action(payload: BulkRequest, s: Session = Depends(_session)) -> BulkResult:
    if not payload.ids:
        return BulkResult(affected=0, ids=[])
    from ..batches import chunks

    # A batch at a time: a whole library's ids is more than SQLite takes in
    # one query.
    rows = [r for part in chunks(payload.ids) for r in s.scalars(select(Game).where(Game.id.in_(part))).all()]
    affected: list[int] = []
    for row in rows:
        if payload.action == "monitor":
            row.monitored = True
        elif payload.action == "unmonitor":
            row.monitored = False
        elif payload.action == "delete":
            covers.remove_cover(row.id)
            s.delete(row)
        affected.append(row.id)
    s.commit()
    return BulkResult(affected=len(affected), ids=affected)


@router.post("/{game_id}/refresh", response_model=GameDetail)
def refresh_game(game_id: int, background: BackgroundTasks, s: Session = Depends(_session)) -> GameDetail:
    """Re-fetch metadata for a single game using whichever provider id
    is set on the row. Honours field_locks. Triggers cover redownload
    when the URL changes."""
    g = s.get(Game, game_id)
    if g is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))

    from .. import metadata as md
    from ..models import _utcnow
    from ..services.rescan import PROVIDER_ID_FIELDS, REFRESHABLE_FIELDS, _apply_candidate

    locks = set(g.field_locks or [])
    candidate = None
    for provider_name, id_field in PROVIDER_ID_FIELDS:
        provider_id = getattr(g, id_field, None)
        if not provider_id:
            continue
        provider = md.get_provider(provider_name)
        if provider is None:
            continue
        try:
            candidate = provider.fetch(str(provider_id))
        except Exception:
            candidate = None
        if candidate is not None:
            break
    g.last_refreshed_at = _utcnow()
    if candidate is not None:
        old_cover = g.cover_url
        if _apply_candidate(g, candidate, locks=locks):
            if g.cover_url and g.cover_url != old_cover:
                background.add_task(covers.download_cover, g.id, g.cover_url)
    s.commit()

    detail = s.scalar(
        select(Game)
        .options(
            selectinload(Game.platform),
            selectinload(Game.editions),
            selectinload(Game.grabs),
        )
        .where(Game.id == g.id)
    )
    # Use the unused REFRESHABLE_FIELDS import explicitly so linters
    # don't flag it; the actual field set lives in rescan.
    _ = REFRESHABLE_FIELDS
    return GameDetail.model_validate(detail)


@router.post("/{game_id}/search", status_code=202)
def search_now(game_id: int, background: BackgroundTasks, s: Session = Depends(_session)) -> dict:
    """Search for this one game now and grab the best release, after the
    response (the same pick as the grab sweep, without its back-off). For
    a request app that just added or re-monitored the game."""
    g = s.get(Game, game_id)
    if g is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    if not g.monitored:
        raise HTTPException(status_code=409, detail=tr("Game isn't monitored"))
    from ..services.grab_sweep import run_grab_sweep

    background.add_task(run_grab_sweep, cap=1, pacing_seconds=0, game_ids=[game_id])
    return {"queued": True, "game_id": game_id}


# --- A bad copy, reported in a request app (Requestarr) ------------------------


READ_ONLY = keep(
    "Arcadarr can't change the game library (it's read-only). Replace the file yourself, then Mark fixed."
)
# Errors that mean the library can't be changed at all (a read-only mount,
# no permission), as opposed to one file going wrong.
READ_ONLY_ERRORS = {errno.EROFS, errno.EACCES, errno.EPERM}


def _library_writable(paths: list[str]) -> bool:
    """Whether Arcadarr may take these files out: their folders must be
    writable (a library mounted read-only is not)."""
    return all(os.access(Path(p).parent, os.W_OK) for p in paths)


def _imported_grabs(s: Session, game_id: int) -> list[Grab]:
    return list(
        s.scalars(
            select(Grab)
            .where(Grab.game_id == game_id, Grab.status == GrabStatus.IMPORTED)
            .order_by(Grab.id.desc())
        )
    )


@router.get("/{game_id}/files")
def game_files(game_id: int, s: Session = Depends(_session)) -> dict:
    """The files Arcadarr has for a game, for a request app's problem
    reports: what Search again would take out, and the releases they came
    from (none for files found in the library or imported by hand)."""
    g = s.get(Game, game_id)
    if g is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    releases: list[str] = []
    for grab in _imported_grabs(s, g.id):
        if grab.release_title not in releases:
            releases.append(grab.release_title)
    return {
        "game_id": g.id,
        "title": g.title,
        "files": [
            {
                "name": Path(e.file_path).name,
                "size_bytes": e.file_size,
                "region": e.region,
                "verification": e.verification_status.value,
            }
            for e in sorted(g.editions, key=lambda e: e.file_path)
        ],
        "releases": releases,
        # Search again can't take files out of a read-only library.
        "read_only": bool(g.editions) and not _library_writable([e.file_path for e in g.editions]),
    }


class BadCopy(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


@router.post("/{game_id}/search-again")
def search_again(
    game_id: int, payload: BadCopy, background: BackgroundTasks, s: Session = Depends(_session)
) -> dict:
    """Someone reported this game's copy as bad (Requestarr's Search again),
    so do what Sonarr and Radarr do: block the releases its files came from
    so they aren't picked again, take every file of the game out of the
    library (to the recycle bin when one is set, else deleted: the admin has
    named and confirmed them), keep the game monitored, and search for
    another copy right after answering. Save states and other extras are
    kept. If the first file can't be taken out, nothing changes; a library
    mounted read-only gets a 409 that says to replace the file by hand."""
    g = s.get(Game, game_id)
    if g is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))
    if not g.editions:
        raise HTTPException(status_code=404, detail=tr("Arcadarr has no files for that game."))
    # Checked before anything changes: no block, no search.
    paths = [e.file_path for e in g.editions]
    if not _library_writable(paths) or any(library_folders.read_only_path(s, p) for p in paths):
        raise HTTPException(status_code=409, detail=tr(READ_ONLY))
    why = "Reported as bad in Requestarr"
    if payload.reason:
        why = f"{why}: {payload.reason.strip()}"
    blocked: list[str] = []
    for grab in _imported_grabs(s, g.id):
        if grab.release_title not in blocked:
            blocklist.add(s, g.id, grab.release_title, grab.indexer_name, why)
            blocked.append(grab.release_title)
    deleted: list[str] = []
    failed = None
    for e in sorted(g.editions, key=lambda e: e.file_path):
        name = Path(e.file_path).name
        try:
            gone = recycle.remove(e.file_path, why)
        except OSError as err:
            log.warning("search again: could not take out %s: %s", e.file_path, err)
            if not deleted and err.errno in READ_ONLY_ERRORS:
                s.rollback()
                raise HTTPException(status_code=409, detail=tr(READ_ONLY)) from err
            failed = name
            break
        if gone != "missing":
            deleted.append(name)
        for extra in s.scalars(select(CompanionFile).where(CompanionFile.edition_id == e.id)):
            extra.edition_id = None
        g.editions.remove(e)
    if failed is not None and not deleted:
        s.rollback()
        raise HTTPException(status_code=500, detail=tr("Arcadarr couldn't delete {failed}.", failed=failed))
    g.monitored = True
    g.last_searched_at = None
    g.search_misses = 0
    s.flush()
    game_status.recompute(g, session=s)
    s.commit()
    if failed is not None:
        raise HTTPException(
            status_code=500,
            detail=tr("Arcadarr couldn't delete {failed}, so it didn't search. Try again.", failed=failed),
        )
    from ..services.grab_sweep import run_grab_sweep

    background.add_task(run_grab_sweep, cap=1, pacing_seconds=0, game_ids=[g.id])
    return {"blocked": blocked, "deleted": deleted, "searching": True}


@router.get("/{game_id}/search-indexers")
def search_indexers_for_game(game_id: int, s: Session = Depends(_session)) -> dict:
    """Search every configured indexer for releases matching this
    game's title. Doesn't grab anything — just shows the operator
    what's out there."""
    g = s.get(Game, game_id)
    if g is None:
        raise HTTPException(status_code=404, detail=tr("Game not found"))

    from ..indexers import categories_for
    from ..services import indexer_registry

    platform = s.get(Platform, g.platform_id)
    cats = categories_for(platform.slug if platform else None)
    try:
        releases = indexer_registry.search_all(
            g.title, categories=cats, platform_slug=platform.slug if platform else None
        )
    except Exception:
        releases = []

    return {
        "query": g.title,
        "platform": platform.slug if platform else None,
        "results": [
            {
                "indexer": r.indexer,
                "title": r.title,
                "download_url": r.download_url,
                "info_hash": r.info_hash,
                "size_bytes": r.size_bytes,
                "seeders": r.seeders,
            }
            for r in releases
        ],
    }


def _media_type_for(path) -> str:
    suffix = path.suffix.lower()
    return {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(suffix, "application/octet-stream")
