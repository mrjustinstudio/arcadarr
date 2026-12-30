"""Aggregator over configured indexer sources.

Right now there are two sources: Prowlarr (one HTTP indexer that
fronts many sites) and Cardigann (a folder of YAML definitions, each
representing one site). This module lets callers — the API layer and,
later, the auto-grab loop — search across all of them with a single
call.

Both Cardigann load results and the module-level cache are exposed so
the Settings UI can surface load errors back to the operator.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..config import settings
from ..indexers.cardigann import (
    CardigannDefinition,
    CardigannLoadResult,
    load_definitions,
)
from ..indexers.prowlarr import ProwlarrIndexer, Release
from ..words import tr


@dataclass
class IndexerStatus:
    name: str
    kind: str  # "prowlarr" | "cardigann"
    configured: bool
    detail: str | None = None
    base_url: str | None = None


_cardigann_cache: CardigannLoadResult = CardigannLoadResult()


def cardigann_definitions() -> list[CardigannDefinition]:
    return list(_cardigann_cache.definitions)


def cardigann_errors() -> list[tuple[str, str]]:
    return list(_cardigann_cache.errors)


def reload_cardigann(indexers_dir: Path | None = None) -> CardigannLoadResult:
    global _cardigann_cache
    target = indexers_dir if indexers_dir is not None else settings.indexers_dir
    target.mkdir(parents=True, exist_ok=True)
    _cardigann_cache = load_definitions(target)
    return _cardigann_cache


def clear_cache() -> None:
    """Test-only helper."""
    global _cardigann_cache
    _cardigann_cache = CardigannLoadResult()


def list_status() -> list[IndexerStatus]:
    out: list[IndexerStatus] = []

    pw = ProwlarrIndexer.from_config()
    out.append(
        IndexerStatus(
            name="Prowlarr",
            kind="prowlarr",
            configured=pw is not None,
            base_url=getattr(pw, "base_url", None),
            detail=None if pw is not None else tr("URL + API key not set."),
        )
    )

    for d in cardigann_definitions():
        out.append(
            IndexerStatus(
                name=d.name,
                kind="cardigann",
                configured=True,
                base_url=d.base_url,
                detail=d.path,
            )
        )

    return out


def _record_health(name: str, *, ok: bool, latency_ms: int, status: str) -> None:
    """Update the IndexerHealth row for ``name`` after each search."""
    try:
        from ..db import SessionLocal
        from ..models import IndexerHealth, _utcnow

        with SessionLocal() as s:
            row = s.get(IndexerHealth, name)
            if row is None:
                row = IndexerHealth(name=name)
                s.add(row)
            if ok:
                row.success_count = (row.success_count or 0) + 1
                row.last_success_at = _utcnow()
            else:
                row.fail_count = (row.fail_count or 0) + 1
                row.last_fail_at = _utcnow()
            row.total_latency_ms = (row.total_latency_ms or 0) + max(0, latency_ms)
            row.last_status = status[:255]
            s.commit()
    except Exception:
        # Never let bookkeeping break the search itself.
        pass


def search_all(
    query: str,
    *,
    categories: list[int] | None = None,
    platform_slug: str | None = None,
    cardigann_timeout: float = 10.0,
) -> list[Release]:
    """Run ``query`` across Prowlarr + every loaded Cardigann definition.
    Failures from individual indexers do not break the aggregate."""
    import time as _time

    results: list[Release] = []

    pw = ProwlarrIndexer.from_config()
    if pw is not None:
        started = _time.perf_counter()
        try:
            hits = pw.search(query, categories=categories)
            results.extend(hits)
            _record_health(
                "Prowlarr",
                ok=True,
                latency_ms=int((_time.perf_counter() - started) * 1000),
                status=f"{len(hits)} results",
            )
        except Exception as e:
            _record_health(
                "Prowlarr",
                ok=False,
                latency_ms=int((_time.perf_counter() - started) * 1000),
                status=str(e)[:200],
            )

    for d in cardigann_definitions():
        started = _time.perf_counter()
        try:
            hits = d.search(query, timeout=cardigann_timeout)
            results.extend(hits)
            _record_health(
                d.name,
                ok=True,
                latency_ms=int((_time.perf_counter() - started) * 1000),
                status=f"{len(hits)} results",
            )
        except Exception as e:
            _record_health(
                d.name,
                ok=False,
                latency_ms=int((_time.perf_counter() - started) * 1000),
                status=str(e)[:200],
            )
            continue

    # Best-effort dedupe by (title, indexer) — same site sometimes lists
    # a torrent twice.
    seen: set[tuple[str, str]] = set()
    deduped: list[Release] = []
    for r in results:
        key = (r.title.casefold(), r.indexer.casefold())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(r)

    return deduped
