"""Platforms list — read-only for now. Editing folder names / region
priority lands in a later batch."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Game, Platform
from ..words import tr
from .schemas import PlatformOut, PlatformWithCount

router = APIRouter(prefix="/api/platforms", tags=["platforms"])


def _session():
    with SessionLocal() as s:
        yield s


@router.get("", response_model=list[PlatformWithCount])
def list_platforms(s: Session = Depends(_session)) -> list[PlatformWithCount]:
    counts = dict(
        s.execute(
            select(Platform.id, func.count(Game.id))
            .outerjoin(Game, Game.platform_id == Platform.id)
            .group_by(Platform.id)
        ).all()
    )
    out: list[PlatformWithCount] = []
    for p in s.scalars(select(Platform).order_by(Platform.name)).all():
        item = PlatformWithCount.model_validate(p)
        item.game_count = counts.get(p.id, 0)
        out.append(item)
    return out


@router.get("/{slug}", response_model=PlatformOut)
def get_platform(slug: str, s: Session = Depends(_session)) -> PlatformOut:
    p = s.scalar(select(Platform).where(Platform.slug == slug))
    if p is None:
        raise HTTPException(status_code=404, detail=tr("Platform not found"))
    return PlatformOut.model_validate(p)


from pydantic import BaseModel, Field  # noqa: E402


class PlatformPatch(BaseModel):
    folder_name: str | None = Field(default=None, max_length=255)
    region_priority: list[str] | None = None
    short_name: str | None = Field(default=None, max_length=32)
    rom_extensions: list[str] | None = None
    enabled: bool | None = None
    # Empty string clears the command (sentinel for "remove the value");
    # None means "field omitted, leave as-is".
    launch_command: str | None = Field(default=None, max_length=512)


@router.patch("/{slug}", response_model=PlatformOut)
def patch_platform(
    slug: str,
    payload: PlatformPatch,
    s: Session = Depends(_session),
) -> PlatformOut:
    p = s.scalar(select(Platform).where(Platform.slug == slug))
    if p is None:
        raise HTTPException(status_code=404, detail=tr("Platform not found"))
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        if key == "folder_name":
            if value is None or not value.strip():
                raise HTTPException(status_code=400, detail=tr("folder_name cannot be empty."))
        # ``enabled`` is the one field where None is a no-op rather than
        # a clear (we don't allow setting it back to "default"); skip if
        # not explicitly provided.
        if key == "enabled" and value is None:
            continue
        if value is None and key != "enabled":
            continue
        setattr(p, key, value)
    s.commit()
    s.refresh(p)
    return PlatformOut.model_validate(p)


# ---------- gamelist.xml exporter ----------
#
# EmulationStation / ES-DE / Batocera read a per-platform gamelist.xml.
# services/gamelist builds it from the metadata Arcadarr already has, and
# can also write it to disk after each import.

from fastapi.responses import Response  # noqa: E402

from ..services import gamelist as gamelist_service  # noqa: E402


@router.get("/{slug}/gamelist.xml")
def export_gamelist(slug: str, s: Session = Depends(_session)) -> Response:
    """Return an EmulationStation-compatible gamelist.xml for this
    platform. Path entries point to the ROM filename, so the file
    drops in next to the ROMs without rewrites."""
    platform = s.scalar(select(Platform).where(Platform.slug == slug))
    if platform is None:
        raise HTTPException(status_code=404, detail=tr("Platform not found"))
    return Response(
        content=gamelist_service.render(s, platform),
        media_type="application/xml",
        headers={
            "Content-Disposition": f'attachment; filename="gamelist-{platform.slug}.xml"',
        },
    )


@router.post("/gamelists/write")
def write_gamelists(s: Session = Depends(_session)) -> dict:
    """Write gamelist.xml for every platform that has ROMs, merging into
    any file already there (see services/gamelist for where it goes)."""
    results = gamelist_service.write_all(s)
    # (an "error" holds only Arcadarr's own words: an UnsafeFile's reason,
    # never a parser's or the system's text, which go to the log)
    # codeql[py/stack-trace-exposure]
    return {"written": sum(1 for r in results if r.get("ok")), "results": results}


# ---------- completeness (services.dat_catalog) ----------


def _platform_or_404(s: Session, slug: str) -> Platform:
    p = s.scalar(select(Platform).where(Platform.slug == slug))
    if p is None:
        raise HTTPException(status_code=404, detail=tr("Platform not found"))
    return p


def _split(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


@router.get("/{slug}/completeness")
def get_completeness(
    slug: str,
    regions: str | None = None,
    include: str | None = None,
    world_counts: bool = True,
    s: Session = Depends(_session),
) -> dict:
    """The system's dat games, owned / wanted / missing. ``regions`` and
    ``include`` are comma-separated: regions as the dat names them ("USA",
    "Japan", "Korea"...), include as kinds ("unlicensed", "demo", "beta",
    "pirate", "aftermarket", "bios", "other"). Empty regions = every region."""
    from ..services import dat_catalog

    return dat_catalog.completeness(
        s,
        _platform_or_404(s, slug),
        regions=_split(regions),
        include=_split(include),
        world_counts=world_counts,
    )


class WantRequest(BaseModel):
    titles: list[str] = Field(default_factory=list, max_length=5000)


@router.post("/{slug}/completeness/want")
def want_titles(slug: str, payload: WantRequest, s: Session = Depends(_session)) -> dict:
    """Add dat titles to the library as wanted games (skips ones already in it)."""
    from ..services import dat_catalog

    added = dat_catalog.want(s, _platform_or_404(s, slug), payload.titles)
    s.commit()
    return {"added": len(added), "game_ids": [g.id for g in added]}
