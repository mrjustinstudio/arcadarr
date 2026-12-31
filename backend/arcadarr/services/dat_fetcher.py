"""Periodic dat fetcher.

Pulls each configured ``DatSource`` URL into
``ARCADARR_DATA_DIR/dats/<classification>/<sanitized-name>.dat`` and
re-indexes the cache after every cycle. Sub-folders are named after
the classification (``no-intro`` / ``redump`` / ``unknown``) so the
existing source classifier picks them up correctly.

Per-source state is stamped on the row (``last_fetched_at``,
``last_status``, ``last_size_bytes``) so operators can spot a stale
mirror without trawling logs.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time

import httpx
from sqlalchemy import select

from .. import verification
from ..config import settings
from ..db import SessionLocal
from ..models import DatSource, _utcnow
from . import reach

log = logging.getLogger(__name__)

DOWNLOAD_TIMEOUT = 60.0
MAX_BYTES = 200 * 1024 * 1024  # 200 MB upper bound; bigger dats are unusual


def _classification_dir(classification: str):
    base = settings.dats_dir / classification
    base.mkdir(parents=True, exist_ok=True)
    return base


def _safe_filename(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-")[:120] or "source"
    if not base.lower().endswith((".dat", ".xml")):
        base += ".dat"
    return base


def fetch_one(source: DatSource) -> dict:
    """Pull one source. Caller owns the session for ``source``.

    Returns a small status dict including ``ok`` and ``size_bytes``.
    """
    headers: dict[str, str] = {}
    if source.auth_header:
        headers["Authorization"] = source.auth_header
    target_dir = _classification_dir(source.classification or "unknown")
    target = target_dir / _safe_filename(source.name)
    tmp = target.with_suffix(target.suffix + ".part")

    try:
        with httpx.Client(timeout=DOWNLOAD_TIMEOUT, follow_redirects=True) as h:
            with h.stream("GET", source.url, headers=headers) as res:
                if res.status_code >= 400:
                    return {"ok": False, "status": f"HTTP {res.status_code}"}
                total = 0
                with tmp.open("wb") as fh:
                    for chunk in res.iter_bytes(64 * 1024):
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > MAX_BYTES:
                            tmp.unlink(missing_ok=True)
                            return {"ok": False, "status": "exceeds 200MB cap"}
                        fh.write(chunk)
        tmp.replace(target)
        return {"ok": True, "status": "ok", "size_bytes": total, "path": str(target)}
    except (*reach.SEND_ERRORS, OSError) as e:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass  # the same reason it failed (a name too long, a full disk)
        why = reach.why(e) if isinstance(e, reach.SEND_ERRORS) else (e.strerror or str(e))
        return {"ok": False, "status": f"error: {why}"}


def run_dat_fetcher() -> dict:
    """Single fetch sweep. Reloads the dat cache afterwards."""
    summary = {"considered": 0, "fetched": 0, "errors": 0}
    settings.dats_dir.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as s:
        sources = s.scalars(select(DatSource).where(DatSource.enabled.is_(True))).all()
        summary["considered"] = len(sources)
        for source in sources:
            # One source that can't be fetched fails alone: the others still run.
            try:
                result = fetch_one(source)
            except Exception as e:  # noqa: BLE001
                log.warning("Dat source %s failed: %s", source.name, e, exc_info=True)
                result = {"ok": False, "status": "error: see the log"}
            source.last_fetched_at = _utcnow()
            source.last_status = (result.get("status") or "")[:64]  # the column holds 64
            if result.get("ok"):
                summary["fetched"] += 1
                source.last_size_bytes = result.get("size_bytes")
            else:
                summary["errors"] += 1
        s.commit()
    if summary["fetched"]:
        verification.load_all_dats(settings.dats_dir)
    return summary


async def dat_fetcher_loop() -> None:
    from . import intervals, loop_status

    while True:
        try:
            if intervals.is_enabled("dat_fetcher"):
                started = time.time()
                summary = await asyncio.to_thread(run_dat_fetcher)
                loop_status.record_run(
                    "dat_fetcher",
                    started_at=started,
                    ok=True,
                    message=(f"fetched {summary['fetched']} of {summary['considered']}"),
                    detail=summary,
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            loop_status.record_run("dat_fetcher", ok=False, message=str(e))

        delay = intervals.get_interval("dat_fetcher")
        loop_status.schedule_next("dat_fetcher", time.time() + delay)
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
