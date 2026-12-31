"""Library list import / export.

Two formats:

- **JSON** — round-trips every operator-meaningful field. The
  primary import format.
- **CSV** — flat, spreadsheet-friendly. Subset of fields. Useful
  for "give me a wanted list to email a friend" workflows.

Imports are *idempotent and additive*. We match an incoming row to an
existing game by ``(platform_slug, slug)`` first, then by
``platform_slug + title`` (case-insensitive). Existing games are
optionally updated when ``update_existing=True``; otherwise the
import only creates new rows. We never delete here.

This is the schema-of-record on import:

    {
        "version": 1,
        "exported_at": "2026-...",
        "games": [
            {
                "platform_slug": "snes",
                "slug": "chrono-trigger",
                "title": "Chrono Trigger",
                "monitored": true,
                "igdb_id": 1234,
                "publisher": "Square",
                "developer": "Square",
                "collections": ["RPG Backlog"]
            },
            ...
        ]
    }
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..csvsafe import plain_cell, spreadsheet_cell
from ..db import SessionLocal
from ..models import MAX_TITLE, Collection, Game, Platform, collection_game, title_fits
from ..words import tr
from .settings import TestValues

router = APIRouter(prefix="/api/lists", tags=["lists"])

EXPORT_VERSION = 1
JSON_FIELDS = (
    "platform_slug",
    "slug",
    "title",
    "monitored",
    "igdb_id",
    "thegamesdb_id",
    "mobygames_id",
    "screenscraper_id",
    "publisher",
    "developer",
    "release_date",
)
CSV_FIELDS = ("platform_slug", "slug", "title", "monitored", "publisher", "developer")


def _session():
    with SessionLocal() as s:
        yield s


def _slugify(text: str) -> str:
    text = (text or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "untitled"


# ---------- Export ----------


def _serialize_game(g: Game, platform_slug: str, collection_names: list[str]) -> dict:
    out: dict[str, Any] = {
        "platform_slug": platform_slug,
        "slug": g.slug,
        "title": g.title,
        "monitored": g.monitored,
        "igdb_id": g.igdb_id,
        "thegamesdb_id": g.thegamesdb_id,
        "mobygames_id": g.mobygames_id,
        "screenscraper_id": g.screenscraper_id,
        "publisher": g.publisher,
        "developer": g.developer,
        "release_date": g.release_date.isoformat() if g.release_date else None,
    }
    if collection_names:
        out["collections"] = collection_names
    return out


def _build_export(s: Session, monitored_only: bool) -> dict:
    q = select(Game)
    if monitored_only:
        q = q.where(Game.monitored.is_(True))
    games = s.scalars(q.order_by(Game.id)).all()
    platforms = {p.id: p for p in s.scalars(select(Platform)).all()}
    collections = {c.id: c for c in s.scalars(select(Collection)).all()}
    games_to_collections: dict[int, list[str]] = {}
    for cid, gid in s.execute(
        select(collection_game.c.collection_id, collection_game.c.game_id),
    ).all():
        col = collections.get(cid)
        if col is None:
            continue
        games_to_collections.setdefault(gid, []).append(col.name)

    rows = []
    for g in games:
        platform = platforms.get(g.platform_id)
        if platform is None:
            continue
        rows.append(_serialize_game(g, platform.slug, games_to_collections.get(g.id, [])))
    return {
        "version": EXPORT_VERSION,
        "exported_at": datetime.now(UTC).isoformat(),
        "monitored_only": monitored_only,
        "games": rows,
    }


@router.get("/export")
def export_list(
    fmt: Literal["json", "csv"] = "json",
    monitored_only: bool = False,
    s: Session = Depends(_session),
) -> StreamingResponse:
    payload = _build_export(s, monitored_only)
    if fmt == "json":
        text = json.dumps(payload, indent=2)
        return StreamingResponse(
            iter([text]),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="arcadarr-library.json"'},
        )

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(CSV_FIELDS))
    writer.writeheader()
    for game in payload["games"]:
        writer.writerow({k: spreadsheet_cell(game.get(k, "")) for k in CSV_FIELDS})
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="arcadarr-library.csv"'},
    )


# ---------- Import ----------


class ImportEntry(BaseModel):
    platform_slug: str
    slug: str | None = None
    title: str
    monitored: bool = True
    igdb_id: int | None = None
    thegamesdb_id: int | None = None
    mobygames_id: int | None = None
    screenscraper_id: int | None = None
    publisher: str | None = None
    developer: str | None = None
    release_date: str | None = None
    collections: list[str] | None = None


class ImportRequest(BaseModel):
    games: list[ImportEntry]
    update_existing: bool = False
    dry_run: bool = False


class ImportResult(BaseModel):
    created: int
    updated: int
    unchanged: int
    skipped: int
    skipped_reasons: list[str]
    dry_run: bool


def _coerce_csv_row(row: dict) -> dict:
    """CSV strings → typed-ish dict suitable for ImportEntry."""
    out = {k: plain_cell(v) for k, v in row.items()}
    if "monitored" in out:
        out["monitored"] = out["monitored"].strip().lower() in (
            "1",
            "true",
            "yes",
            "y",
            "t",
        )
    for k in ("igdb_id", "thegamesdb_id", "mobygames_id", "screenscraper_id"):
        v = out.get(k)
        if v in (None, ""):
            out[k] = None
        else:
            try:
                out[k] = int(v)
            except (TypeError, ValueError):
                out[k] = None
    return {k: v for k, v in out.items() if v not in ("", None) or k == "monitored"}


def _apply_import(
    s: Session,
    request: ImportRequest,
) -> ImportResult:
    platforms = {p.slug: p for p in s.scalars(select(Platform)).all()}

    created = updated = unchanged = skipped = 0
    reasons: list[str] = []

    # Cache collections by name so we don't hit the DB per row.
    collection_cache: dict[str, Collection] = {c.name: c for c in s.scalars(select(Collection)).all()}
    # Existing (collection_id, game_id) pairs to avoid duplicate inserts.
    existing_pairs: set[tuple[int, int]] = {
        tuple(row)
        for row in s.execute(
            select(collection_game.c.collection_id, collection_game.c.game_id),
        ).all()
    }

    for entry in request.games:
        platform = platforms.get(entry.platform_slug)
        if platform is None:
            skipped += 1
            reasons.append(f"unknown platform: {entry.platform_slug}")
            continue
        if not title_fits(entry.title):
            skipped += 1
            reasons.append(f"title longer than {MAX_TITLE} characters: {entry.title[:40]}…")
            continue

        slug = entry.slug or _slugify(entry.title)
        existing = s.scalar(
            select(Game).where(
                Game.platform_id == platform.id,
                Game.slug == slug,
            ),
        )
        if existing is None:
            existing = s.scalar(
                select(Game).where(
                    Game.platform_id == platform.id,
                    Game.title.ilike(entry.title),
                ),
            )

        if existing is None:
            game = Game(
                title=entry.title,
                slug=slug,
                platform_id=platform.id,
                igdb_id=entry.igdb_id,
                thegamesdb_id=entry.thegamesdb_id,
                mobygames_id=entry.mobygames_id,
                screenscraper_id=entry.screenscraper_id,
                publisher=entry.publisher,
                developer=entry.developer,
                monitored=entry.monitored,
            )
            if not request.dry_run:
                s.add(game)
                s.flush()
            created += 1
        elif request.update_existing:
            changed = False
            cuts = s.get_bind().dialect.name != "sqlite"
            for field in (
                "title",
                "publisher",
                "developer",
                "igdb_id",
                "thegamesdb_id",
                "mobygames_id",
                "screenscraper_id",
                "monitored",
            ):
                new_val = getattr(entry, field, None)
                if isinstance(new_val, str) and field in ("publisher", "developer") and cuts:
                    # Saved cut to fit on Postgres (models.Clipped): compare
                    # the cut form, or a long one is "updated" every import.
                    new_val = new_val[: Game.__table__.c[field].type.impl.length]
                if new_val is not None and getattr(existing, field) != new_val:
                    if not request.dry_run:
                        setattr(existing, field, new_val)
                    changed = True
            if changed:
                updated += 1
            else:
                unchanged += 1
            game = existing
        else:
            unchanged += 1
            game = existing

        if entry.collections and not request.dry_run:
            for cname in entry.collections:
                col = collection_cache.get(cname)
                if col is None:
                    col = Collection(name=cname, slug=_slugify(cname))
                    s.add(col)
                    s.flush()
                    collection_cache[cname] = col
                pair = (col.id, game.id)
                if pair not in existing_pairs:
                    s.execute(
                        collection_game.insert().values(
                            collection_id=col.id,
                            game_id=game.id,
                        ),
                    )
                    existing_pairs.add(pair)

    if request.dry_run:
        s.rollback()
    else:
        s.commit()

    return ImportResult(
        created=created,
        updated=updated,
        unchanged=unchanged,
        skipped=skipped,
        skipped_reasons=reasons[:50],
        dry_run=request.dry_run,
    )


# A whole library's list (export, then import elsewhere).
IMPORT_MAX_BYTES = 32 * 1024 * 1024


@router.post("/import", response_model=ImportResult, max_body_size=IMPORT_MAX_BYTES)
def import_list(
    payload: ImportRequest,
    s: Session = Depends(_session),
) -> ImportResult:
    if not payload.games:
        raise HTTPException(status_code=400, detail=tr("No games supplied."))
    return _apply_import(s, payload)


class CsvImportRequest(BaseModel):
    csv_text: str
    update_existing: bool = False
    dry_run: bool = False


@router.post("/import-csv", response_model=ImportResult, max_body_size=IMPORT_MAX_BYTES)
def import_csv(
    payload: CsvImportRequest,
    s: Session = Depends(_session),
) -> ImportResult:
    reader = csv.DictReader(io.StringIO(payload.csv_text))
    entries: list[ImportEntry] = []
    for raw in reader:
        try:
            entries.append(ImportEntry(**_coerce_csv_row(raw)))
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail=tr("Bad CSV row {raw}: {e}", raw=raw, e=e),
            ) from e
    if not entries:
        raise HTTPException(status_code=400, detail=tr("CSV produced zero rows."))
    req = ImportRequest(
        games=entries,
        update_existing=payload.update_existing,
        dry_run=payload.dry_run,
    )
    return _apply_import(s, req)


# ---------- Import list sources (import_lists/) ----------
#
# Outside lists that the import_lists loop syncs from: a custom JSON URL
# and another Arcadarr. Settings live under import_lists.* (Settings >
# Lists); these routes test them and run a sync on demand.


class ListSourceOut(BaseModel):
    name: str
    label: str
    configured: bool


@router.get("/sources", response_model=list[ListSourceOut])
def list_sources() -> list[ListSourceOut]:
    from .. import import_lists

    return [
        ListSourceOut(name=cls.name, label=cls.label, configured=cls.from_config() is not None)
        for cls in import_lists.LIST_CLASSES
    ]


@router.post("/sources/{name}/test")
def test_source(name: str, payload: TestValues | None = None) -> dict:
    """Reads the list with the values in the body (the form, saved or not)."""
    from .. import import_lists, runtime_config
    from .settings import test_overrides

    if name not in import_lists.LISTS:
        raise HTTPException(status_code=404, detail=tr("Unknown list: {name}", name=name))
    with runtime_config.overriding(test_overrides(payload)):
        ok, message = import_lists.test_list(name)
    # (message is an ImportListError's text, always Arcadarr's own words: a
    # failed connection says why in words from services/reach, not httpx's)
    # codeql[py/stack-trace-exposure]
    return {"ok": ok, "message": message}


@router.post("/sources/sync")
def sync_sources(dry_run: bool = False, only: str | None = None) -> dict:
    """Read every configured list now and add the games that are new.
    ``dry_run`` reports what would be added without adding it."""
    from .. import import_lists

    if only is not None and only not in import_lists.LISTS:
        raise HTTPException(status_code=404, detail=tr("Unknown list: {only}", only=only))
    return import_lists.sync(dry_run=dry_run, only=only)
