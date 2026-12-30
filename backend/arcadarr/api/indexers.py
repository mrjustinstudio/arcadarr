"""Indexer control surface — Prowlarr + Cardigann.

- ``GET  /api/indexers`` — list configured indexers + load errors
- ``POST /api/indexers/test/prowlarr`` — credential check
- ``POST /api/indexers/cardigann/refresh`` — reload YAML defs from disk
- ``GET  /api/indexers/search?q=…&platform=…`` — aggregate query
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from .. import runtime_config
from ..indexers import categories_for
from ..indexers.prowlarr import ProwlarrIndexer
from ..services import indexer_registry
from ..words import tr
from .schemas import (
    CardigannLoadError,
    IndexerStatusOut,
    ReleaseOut,
    TestConnectionResult,
)
from .settings import TestValues, test_overrides

router = APIRouter(prefix="/api/indexers", tags=["indexers"])


@router.get("", response_model=list[IndexerStatusOut])
def list_indexers() -> list[IndexerStatusOut]:
    return [
        IndexerStatusOut(
            name=s.name,
            kind=s.kind,
            configured=s.configured,
            base_url=s.base_url,
            detail=s.detail,
        )
        for s in indexer_registry.list_status()
    ]


@router.get("/cardigann/errors", response_model=list[CardigannLoadError])
def cardigann_errors() -> list[CardigannLoadError]:
    return [CardigannLoadError(path=p, message=m) for p, m in indexer_registry.cardigann_errors()]


@router.post("/cardigann/refresh", response_model=list[IndexerStatusOut])
def refresh_cardigann() -> list[IndexerStatusOut]:
    indexer_registry.reload_cardigann()
    return list_indexers()


@router.post("/test/prowlarr", response_model=TestConnectionResult)
def test_prowlarr(payload: TestValues | None = None) -> TestConnectionResult:
    """Checks the URL and key in the body (the form, saved or not)."""
    with runtime_config.overriding(test_overrides(payload)):
        pw = ProwlarrIndexer.from_config()
        if pw is None:
            return TestConnectionResult(ok=False, message=tr("Prowlarr URL + API key not configured."))
        ok, msg = pw.test_connection()
    return TestConnectionResult(ok=ok, message=msg)


@router.get("/search", response_model=list[ReleaseOut])
def search_indexers(
    q: str = Query(min_length=1),
    platform: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ReleaseOut]:
    cats = categories_for(platform)
    if not indexer_registry.list_status() or not any(s.configured for s in indexer_registry.list_status()):
        raise HTTPException(
            status_code=400,
            detail=(
                tr(
                    "No indexer configured. Set Prowlarr URL+key in Settings → Indexers, "
                    "or drop a Cardigann YAML in the indexers folder."
                )
            ),
        )

    releases = indexer_registry.search_all(q, categories=cats, platform_slug=platform)[:limit]
    return [
        ReleaseOut(
            indexer=r.indexer,
            title=r.title,
            download_url=r.download_url,
            info_hash=r.info_hash,
            size_bytes=r.size_bytes,
            seeders=r.seeders,
            publish_date=r.publish_date,
            categories=r.categories,
        )
        for r in releases
    ]


# ---------- indexer health ----------


@router.get("/health")
def list_health() -> dict:
    from sqlalchemy import select

    from ..db import SessionLocal
    from ..models import IndexerHealth

    with SessionLocal() as s:
        rows = s.scalars(select(IndexerHealth).order_by(IndexerHealth.name)).all()
        out = []
        for r in rows:
            total = (r.success_count or 0) + (r.fail_count or 0)
            avg_ms = int((r.total_latency_ms or 0) / total) if total else 0
            out.append(
                {
                    "name": r.name,
                    "success_count": r.success_count or 0,
                    "fail_count": r.fail_count or 0,
                    "success_rate": round((r.success_count or 0) / total, 3) if total else None,
                    "avg_latency_ms": avg_ms,
                    "last_success_at": str(r.last_success_at) if r.last_success_at else None,
                    "last_fail_at": str(r.last_fail_at) if r.last_fail_at else None,
                    "last_status": r.last_status,
                }
            )
    return {"indexers": out}
