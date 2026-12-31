"""Manual import — scan + run.

The actual hashing / verification / edition-creation lives in
``services.import_pipeline``; this module is just the HTTP shape and
the path-safety guard.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import runtime_config, typed_path
from ..config import settings
from ..db import SessionLocal
from ..models import Platform
from ..services import import_pipeline, library_folders, library_scan
from ..words import tr
from .schemas import ImportCandidate, ImportRunRequest

router = APIRouter(prefix="/api/import", tags=["import"])

SCAN_MAX_FILES = 5000


def _session():
    with SessionLocal() as s:
        yield s


def _safe_resolve(raw: str) -> Path:
    """Refuse paths outside the configured library / data dir."""
    # (Admin only (POST /api/import/scan). This is the check itself: the path is
    # resolved (links followed), then must be inside the data folder or a
    # library folder, or it's refused below.)
    try:
        # (The same admin-typed path, checked below.)
        # codeql[py/path-injection]
        typed = typed_path.typed(raw)
    except typed_path.NotAPath as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    # codeql[py/path-injection]
    candidate = typed.resolve()
    allowed_roots = [settings.data_dir.resolve()]
    with SessionLocal() as s:
        allowed_roots += [r.resolve() for r in library_folders.roots(s)]
    for root in allowed_roots:
        try:
            candidate.relative_to(root)
            return candidate
        except ValueError:
            continue
    raise HTTPException(
        status_code=400,
        detail=tr("Path '{raw}' is outside the configured library / data dirs.", raw=raw),
    )


@router.post("/scan", response_model=list[ImportCandidate])
def scan(
    path: str = Query(..., description="Folder to scan; must be under library_dir or data_dir"),
    s: Session = Depends(_session),
) -> list[ImportCandidate]:
    root = _safe_resolve(path)
    if not root.exists():
        raise HTTPException(status_code=404, detail=tr("Path does not exist: {root}", root=root))
    if not root.is_dir():
        raise HTTPException(status_code=400, detail=tr("Not a directory: {root}", root=root))

    ext_map = import_pipeline.platform_extension_map(s)
    candidates: list[ImportCandidate] = []
    seen = 0

    for file in root.rglob("*"):
        if not file.is_file():
            continue
        seen += 1
        if seen > SCAN_MAX_FILES:
            break

        ext = file.suffix.lower()
        platform = ext_map.get(ext)
        proposed_title = import_pipeline.normalize_title(file.name)
        proposed_game_id = None
        if platform is not None and proposed_title:
            match = import_pipeline.match_game(proposed_title, platform.id, s)
            if match is not None:
                proposed_game_id = match.id

        candidates.append(
            ImportCandidate(
                file_path=str(file),
                file_size=file.stat().st_size,
                extension=ext,
                proposed_platform_slug=platform.slug if platform is not None else None,
                proposed_title=proposed_title,
                proposed_game_id=proposed_game_id,
            )
        )

    candidates.sort(key=lambda c: (c.proposed_platform_slug is None, c.file_path))
    return candidates


# Up to SCAN_MAX_FILES candidates, each with its path.
@router.post("/run", max_body_size=8 * 1024 * 1024)
def run(
    payload: ImportRunRequest = Body(...),
    s: Session = Depends(_session),
) -> dict:
    """Create Editions for the approved file paths. Files without a
    matching game are skipped; their paths come back in ``skipped``."""
    imported: list[int] = []
    skipped: list[str] = []

    for raw in payload.file_paths:
        try:
            fp = _safe_resolve(raw)
        except HTTPException:
            skipped.append(raw)
            continue
        if not fp.exists() or not fp.is_file():
            skipped.append(raw)
            continue

        try:
            edition = import_pipeline.import_path(s, fp)
        except library_folders.OfflineFolder as e:
            s.rollback()
            raise HTTPException(status_code=409, detail=str(e)) from e
        if edition is None:
            skipped.append(raw)
            continue
        s.flush()
        imported.append(edition.id)

    s.commit()
    return {"imported": imported, "skipped": skipped}


# ---------- library scan (import in place) ----------


class LibraryScanRequest(BaseModel):
    systems: list[str] | None = None
    monitor: bool = False
    hash_max_mb: int = Field(default=1024, ge=0, le=65536)


def _scan_root() -> Path:
    """The library folder the wizard recorded (``library.root``) when it is
    inside the mounted library, otherwise the library itself."""
    if settings.library_dir is None:
        raise HTTPException(
            status_code=400, detail=tr("No library folder is configured (ARCADARR_LIBRARY_DIR).")
        )
    lib = settings.library_dir.resolve()
    raw = runtime_config.get_with_fallback("library.root", None)
    if raw:
        try:
            candidate = typed_path.typed(raw).resolve()
            candidate.relative_to(lib)
            if candidate.is_dir():
                return candidate
        except ValueError:
            pass
    return lib


@router.get("/library-scan")
def library_scan_state() -> dict:
    """Progress of the current (or last) library scan, plus the system
    folders a scan would read and the ones it would skip."""
    out = library_scan.state()
    try:
        root = _scan_root()
        with SessionLocal() as s:
            rows = s.scalars(select(Platform)).all()
            slugs = {p.slug for p in rows}
            own = library_scan.own_folder_names(rows)
        pairs, skipped = library_scan.plan(root, slugs, own)
        out["available"] = [{"folder": f, "platform": slug} for f, slug in pairs]
        out["unrecognised"] = skipped
        out["scan_root"] = str(root)
    except HTTPException as e:
        out["available"] = []
        out["unrecognised"] = []
        out["scan_root"] = None
        # (detail is Arcadarr's own words, from _safe_resolve above)
        # codeql[py/stack-trace-exposure]
        out["problem"] = e.detail
    except OSError as e:
        logging.getLogger(__name__).warning("Library scan: %s", e)
        out["available"] = []
        out["unrecognised"] = []
        out["scan_root"] = None
        out["problem"] = tr(
            "Arcadarr couldn't read the library folder. Check that it's there and Arcadarr may read it."
        )
    return out


@router.post("/library-scan", status_code=202)
def library_scan_start(payload: LibraryScanRequest = Body(default_factory=LibraryScanRequest)) -> dict:
    """Record the ROMs already in the library where they are: nothing is
    moved, copied, renamed or written in the library folder."""
    root = _scan_root()
    try:
        return library_scan.start(
            root,
            systems=payload.systems,
            monitor=payload.monitor,
            hash_max_bytes=payload.hash_max_mb * 1024 * 1024,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@router.post("/library-scan/stop")
def library_scan_stop() -> dict:
    return library_scan.stop()
