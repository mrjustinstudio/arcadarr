"""Settings > Library folders: the folders that hold ROMs (Radarr's root folders).

GET    /api/library-folders           every folder, and where new files go
POST   /api/library-folders           add one {name, path, read_only}
PATCH  /api/library-folders/{id}      rename, change the path or read-only
DELETE /api/library-folders/{id}      remove one no game uses
PUT    /api/library-folders/defaults  {"default": 2, "systems": {"snes": 3}}
POST   /api/library-folders/{id}/scan scan it in place (services/library_scan)

Same shape as Bindarr's. Folder 1 is the install's own folder
(ARCADARR_LIBRARY_DIR or the wizard's folder): it can be renamed but not
moved, made read-only or removed. Nothing here moves, renames or deletes a
file. See services/library_folders.py.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import runtime_config
from ..db import SessionLocal
from ..models import Game, LibraryFolder, Platform
from ..services import library_dir
from ..services import library_folders as lf
from ..services.library_folders import FolderError
from ..words import tr

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/library-folders", tags=["library folders"])


def _session():
    with SessionLocal() as s:
        yield s


def _bad(e: FolderError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(e))


class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    path: str = Field(min_length=1, max_length=1024)
    read_only: bool = False


class FolderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    path: str | None = Field(default=None, min_length=1, max_length=1024)
    read_only: bool | None = None


class DefaultsIn(BaseModel):
    default: int | None = None
    systems: dict[str, int | None] = Field(default_factory=dict)


def as_dict(f: LibraryFolder, s: Session, *, default_id: int, systems: dict[str, int]) -> dict:
    root = lf.path_of(f)
    free, total = lf.space(f)
    reason = lf.offline_reason(f, s)
    return {
        "id": f.id,
        "name": f.name,
        "path": str(root) if root is not None else None,
        "read_only": bool(f.read_only),
        # False: Arcadarr can't write here (a read-only mount); None: unknown.
        "writable": None if f.read_only else lf.writable(f),
        "online": reason is None,
        # Why it's offline: unreachable, hung, or empty (known to hold
        # known_items ROMs); the page says so in words.
        "offline_reason": reason,
        "known_items": lf.known_items(s, f) if reason == "empty" else None,
        "free_bytes": free,
        "total_bytes": total,
        "main": f.id == lf.MAIN_ID,
        "default": f.id == default_id,
        "systems": sorted(slug for slug, fid in systems.items() if fid == f.id),
    }


def _effective_default(s: Session) -> int:
    chosen = lf.default_id()
    f = s.get(LibraryFolder, chosen) if chosen else None
    return f.id if f is not None and not f.read_only else lf.MAIN_ID


def _listing(s: Session) -> dict:
    rows = lf.all_folders(s)
    lf.warm(rows)  # every folder at once: a hung share can't slow the list
    default = _effective_default(s)
    systems = lf.system_choices(s)
    s.commit()  # folder 1 may have just been made
    return {
        "folders": [as_dict(f, s, default_id=default, systems=systems) for f in rows],
        "defaults": {"default": default, "systems": systems},
        # False: Arcadarr reads the library in place and files nothing
        # (Settings > Maintenance > Library > File imports, or
        # ARCADARR_LIBRARY_ORGANIZE), so a folder it can't write is fine.
        "organize": library_dir.organizes(),
    }


def _folder(s: Session, folder_id: int) -> LibraryFolder:
    f = s.get(LibraryFolder, folder_id)
    if f is None:
        raise HTTPException(
            status_code=404, detail=tr("There's no library folder {folder_id}.", folder_id=folder_id)
        )
    return f


@router.get("")
def list_folders(s: Session = Depends(_session)) -> dict:
    return _listing(s)


@router.post("", status_code=201)
def add_folder(payload: FolderIn, s: Session = Depends(_session)) -> dict:
    try:
        path = lf.check_new_path(s, payload.path)
    except FolderError as e:
        raise _bad(e) from e
    f = LibraryFolder(name=payload.name.strip(), path=str(path), read_only=payload.read_only)
    s.add(f)
    s.commit()
    lf.forget_probes()
    return as_dict(f, s, default_id=_effective_default(s), systems=lf.system_choices(s))


@router.patch("/{folder_id}")
def update_folder(folder_id: int, payload: FolderUpdate, s: Session = Depends(_session)) -> dict:
    f = _folder(s, folder_id)
    data = payload.model_dump(exclude_unset=True)
    try:
        if data.get("name"):
            f.name = data["name"].strip()
        if data.get("path"):
            if f.id == lf.MAIN_ID:
                raise FolderError(
                    tr(
                        "This folder's place is set by ARCADARR_LIBRARY_DIR (or the setup wizard). "
                        "Change it there."
                    )
                )
            if lf.has_files(s, f):
                # Its games' files are recorded at the old path; a new path
                # would leave them in no folder.
                raise FolderError(
                    tr(
                        "Games are recorded in “{name}” at its present path, so the path stays. "
                        "Add the new place as another folder instead.",
                        name=f.name,
                    )
                )
            f.path = str(lf.check_new_path(s, data["path"], folder_id=f.id))
        if data.get("read_only") is not None and bool(data["read_only"]) != bool(f.read_only):
            if f.id == lf.MAIN_ID and data["read_only"]:
                raise FolderError(
                    tr(
                        "The main library folder can't be read-only: new games need somewhere to go. "
                        "For an in-place library, turn off Settings > Maintenance > Library > File imports."
                    )
                )
            f.read_only = bool(data["read_only"])
    except FolderError as e:
        s.rollback()
        raise _bad(e) from e
    if f.read_only:
        # A read-only folder can't be anyone's choice: they fall back.
        s.execute(update(Game).where(Game.library_folder_id == f.id).values(library_folder_id=None))
        s.execute(update(Platform).where(Platform.library_folder_id == f.id).values(library_folder_id=None))
    s.commit()
    if f.read_only and lf.default_id() == f.id:
        runtime_config.set_value(lf.DEFAULT_KEY, "")
    lf.forget_probes()
    return as_dict(f, s, default_id=_effective_default(s), systems=lf.system_choices(s))


@router.delete("/{folder_id}", status_code=204)
def delete_folder(folder_id: int, s: Session = Depends(_session)) -> None:
    f = _folder(s, folder_id)
    if f.id == lf.MAIN_ID:
        raise HTTPException(status_code=400, detail=tr("The main library folder can't be removed."))
    if lf.has_files(s, f):
        raise HTTPException(
            status_code=400,
            detail=tr(
                "Games are recorded in “{name}”, so it stays. Its files are never deleted.", name=f.name
            ),
        )
    s.execute(update(Game).where(Game.library_folder_id == f.id).values(library_folder_id=None))
    s.execute(update(Platform).where(Platform.library_folder_id == f.id).values(library_folder_id=None))
    s.delete(f)
    s.commit()
    if lf.default_id() == folder_id:
        runtime_config.set_value(lf.DEFAULT_KEY, "")


@router.put("/defaults")
def set_defaults(payload: DefaultsIn, s: Session = Depends(_session)) -> dict:
    """Where new files go: the default folder, and a folder per system.
    A system set to null follows the default again."""
    try:
        lf.check_choice(s, payload.default)
        platforms = {
            p.slug: p for p in s.scalars(select(Platform).where(Platform.slug.in_(list(payload.systems))))
        }
        for slug, folder_id in payload.systems.items():
            if slug not in platforms:
                raise FolderError(tr("“{slug}” isn't a system Arcadarr knows.", slug=slug))
            lf.check_choice(s, folder_id)
    except FolderError as e:
        raise _bad(e) from e
    for slug, folder_id in payload.systems.items():
        platforms[slug].library_folder_id = folder_id
    s.commit()
    if "default" in payload.model_fields_set:
        runtime_config.set_value(lf.DEFAULT_KEY, "" if payload.default is None else str(payload.default))
    return _listing(s)


class ScanIn(BaseModel):
    systems: list[str] | None = None
    # Games the scan adds start unmonitored unless asked: a big archive
    # starts no downloads.
    monitor: bool = False
    hash_max_mb: int = Field(default=1024, ge=0, le=65536)


@router.post("/{folder_id}/empty")
def confirm_empty(folder_id: int, s: Session = Depends(_session)) -> dict:
    """The admin says this folder really is empty (cleared on purpose), so it
    counts as online again. Only for a folder that's offline because it's
    empty; the next scan that finds files there undoes it. Its games' files
    then show as missing, as for any file that's gone."""
    f = _folder(s, folder_id)
    if lf.offline_reason(f, s) != "empty":
        raise HTTPException(
            status_code=409, detail=tr("“{name}” isn't offline for being empty.", name=f.name)
        )
    f.empty_confirmed = True
    f.last_scan_items = 0
    s.commit()
    lf.forget_probes()
    log.info("Library folder %s marked as really empty", f.id)
    return as_dict(f, s, default_id=_effective_default(s), systems=lf.system_choices(s))


@router.post("/{folder_id}/scan", status_code=202)
def scan_folder(folder_id: int, payload: ScanIn | None = None, s: Session = Depends(_session)) -> dict:
    """Record the ROMs already in this folder where they are (Import > Scan
    my library, for this folder): nothing is moved, copied, renamed or
    written in the folder. Progress: GET /api/import/library-scan."""
    from ..services import library_scan

    payload = payload or ScanIn()
    f = _folder(s, folder_id)
    root = lf.path_of(f)
    if root is None:
        raise HTTPException(status_code=400, detail=tr("No library folder is set yet."))
    if not lf.online(f, s):
        raise HTTPException(status_code=409, detail=tr("“{name}” can't be reached right now.", name=f.name))
    try:
        return library_scan.start(
            root,
            systems=payload.systems,
            monitor=payload.monitor,
            hash_max_bytes=payload.hash_max_mb * 1024 * 1024,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
