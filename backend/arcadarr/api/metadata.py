"""Metadata provider control surface.

- ``GET /api/metadata/providers`` — list providers + configured/connected state
- ``GET /api/metadata/search`` — direct provider search (chain or specific)
- ``POST /api/metadata/test/{provider}`` — credential check
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from .. import metadata as md
from .. import runtime_config
from ..db import SessionLocal
from ..services import library_match, online_art
from ..words import tr
from .schemas import GameCandidateOut, TestConnectionResult
from .settings import TestValues, test_overrides

router = APIRouter(prefix="/api/metadata", tags=["metadata"])


class ProviderInfo(BaseModel):
    name: str
    configured: bool


@router.get("/providers", response_model=list[ProviderInfo])
def list_providers() -> list[ProviderInfo]:
    out: list[ProviderInfo] = []
    for cls in md.PROVIDER_CLASSES:
        try:
            instance = cls.from_config()
        except Exception:
            instance = None
        out.append(ProviderInfo(name=cls.name, configured=instance is not None))
    return out


@router.get("/search", response_model=list[GameCandidateOut])
def search_providers(
    q: str = Query(min_length=1),
    platform: str | None = Query(default=None),
    provider: str | None = Query(default=None, description="Restrict to a single provider"),
) -> list[GameCandidateOut]:
    if provider:
        p = md.get_provider(provider)
        if p is None:
            raise HTTPException(
                status_code=400,
                detail=tr("Provider '{provider}' is not configured", provider=provider),
            )
        candidates = p.search(q, platform)
    else:
        candidates = md.search_metadata(q, platform_slug=platform)
    return [
        GameCandidateOut(
            provider=c.provider,
            provider_id=c.provider_id,
            title=c.title,
            platform_slug=c.platform_slug,
            cover_url=c.cover_url,
            description=c.description,
            developer=c.developer,
            publisher=c.publisher,
            release_date=c.release_date,
            score=c.score,
        )
        for c in candidates
    ]


@router.get("/lookup", response_model=GameCandidateOut)
def lookup(
    provider: str = Query(min_length=1, max_length=64),
    provider_id: str = Query(min_length=1, max_length=64),
    platform: str | None = Query(default=None, max_length=64),
) -> GameCandidateOut:
    """One game by provider id, plus the library's copy of it on
    ``platform`` (or the provider's own platform). Lets a request app
    re-read a search result by id instead of trusting a browser."""
    p = md.get_provider(provider)
    if p is None:
        raise HTTPException(
            status_code=404, detail=tr("Provider '{provider}' is not configured", provider=provider)
        )
    try:
        c = p.fetch(provider_id)
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=tr("{provider} lookup failed", provider=provider)
        ) from exc
    if c is None:
        raise HTTPException(status_code=404, detail=tr("Candidate not found at provider"))
    out = GameCandidateOut(
        provider=c.provider,
        provider_id=c.provider_id,
        title=c.title,
        platform_slug=platform or c.platform_slug,
        cover_url=c.cover_url,
        description=c.description,
        developer=c.developer,
        publisher=c.publisher,
        release_date=c.release_date,
        score=c.score,
    )
    with SessionLocal() as s:
        library_match.annotate(s, out)
    return out


@router.post("/test/{provider}", response_model=TestConnectionResult)
def test_connection(provider: str, payload: TestValues | None = None) -> TestConnectionResult:
    """Checks the keys in the body (the form, saved or not)."""
    with runtime_config.overriding(test_overrides(payload)):
        p = md.get_provider(provider)
        if p is None:
            return TestConnectionResult(
                ok=False, message=tr("{provider} is not configured.", provider=provider)
            )
        ok, msg = p.test_connection()
    return TestConnectionResult(ok=ok, message=msg)


class BoxArtStatus(BaseModel):
    ready: bool
    running: bool
    # The system being read: "Commodore 64, 1 of 35".
    stage: str | None = None
    missing: int
    # Of those, how many show a screenshot from ES-DE's media folder.
    screenshots: int
    unchecked: int
    checked: int
    total: int
    found: int
    started_at: str | None = None
    finished_at: str | None = None
    # Finished, but something about it isn't normal (nothing found at all).
    warning: str | None = None
    error: str | None = None


class BoxArtRun(BaseModel):
    # True: also look again for games IGDB didn't have last time.
    retry: bool = False


@router.get("/box-art", response_model=BoxArtStatus)
def box_art_status() -> BoxArtStatus:
    """Missing box art and the IGDB lookup's progress."""
    return BoxArtStatus(**online_art.status())


@router.post("/box-art", response_model=BoxArtStatus, status_code=202)
def box_art_run(payload: BoxArtRun | None = None) -> BoxArtStatus:
    """Start looking up box art on IGDB for games that have none."""
    if not online_art.status()["ready"]:
        raise HTTPException(status_code=400, detail=tr("Add an IGDB Client ID and Client secret first."))
    if not online_art.start(retry=bool(payload and payload.retry)):
        raise HTTPException(status_code=409, detail=tr("Box art lookups are already running."))
    return BoxArtStatus(**online_art.status())
