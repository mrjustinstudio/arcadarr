"""Import lists — registry, settings and the sync.

``sync()`` reads every configured list and adds the games that aren't
in the library yet. It runs on the ``import_lists`` loop (Settings >
Schedules) and from Settings > Lists on demand.

Shared settings:

- ``import_lists.monitor`` — add new games as monitored (default true),
  so the next grab sweep looks for them.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from .. import runtime_config
from ..words import tr, tr_n
from . import arcadarr_instance, custom
from .arcadarr_instance import ArcadarrList
from .base import ImportListError
from .custom import CustomList

log = logging.getLogger(__name__)

MONITOR_KEY = "import_lists.monitor"

LIST_CLASSES = [CustomList, ArcadarrList]
LISTS = {cls.name: cls for cls in LIST_CLASSES}

SETTINGS_KEYS: frozenset[str] = frozenset(
    (MONITOR_KEY, *custom.SETTINGS_KEYS, *arcadarr_instance.SETTINGS_KEYS)
)
SECRET_SETTINGS: frozenset[str] = frozenset((*custom.SECRET_SETTINGS, *arcadarr_instance.SECRET_SETTINGS))

__all__ = [
    "LISTS",
    "SECRET_SETTINGS",
    "SETTINGS_KEYS",
    "ImportListError",
    "configured",
    "import_lists_loop",
    "run_import_lists",
    "sync",
    "test_list",
]


def _monitor_new() -> bool:
    raw = runtime_config.get_with_fallback(MONITOR_KEY)
    if raw is None or str(raw).strip() == "":
        return True
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def configured() -> list:
    return [lst for lst in (cls.from_config() for cls in LIST_CLASSES) if lst is not None]


def test_list(name: str) -> tuple[bool, str]:
    cls = LISTS.get(name)
    if cls is None:
        return False, tr("Unknown list: {name}", name=name)
    lst = cls.from_config()
    if lst is None:
        return False, tr("{label} isn't set up yet", label=cls.label)
    try:
        entries = lst.fetch()
    except ImportListError as e:
        return False, str(e)
    return True, tr_n(len(entries), "Found {n} game", "Found {n} games")


def sync(*, dry_run: bool = False, only: str | None = None) -> dict[str, Any]:
    """Read each configured list and add its new games. Never removes."""
    from ..api.lists import ImportEntry, ImportRequest, _apply_import
    from ..db import SessionLocal

    monitor = _monitor_new()
    results: list[dict[str, Any]] = []
    for lst in configured():
        if only and lst.name != only:
            continue
        row: dict[str, Any] = {"list": lst.name, "label": lst.label}
        try:
            entries = lst.fetch()
        except ImportListError as e:
            row.update(ok=False, error=str(e))
            results.append(row)
            log.warning("import list %s failed: %s", lst.name, e)
            continue
        games = [ImportEntry(**e, monitored=monitor) for e in entries]
        row["found"] = len(games)
        if games:
            with SessionLocal() as s:
                outcome = _apply_import(s, ImportRequest(games=games, update_existing=False, dry_run=dry_run))
            row.update(
                ok=True,
                added=outcome.created,
                already_had=outcome.unchanged,
                skipped=outcome.skipped,
                skipped_reasons=outcome.skipped_reasons[:10],
            )
        else:
            row.update(ok=True, added=0, already_had=0, skipped=0, skipped_reasons=[])
        results.append(row)
    return {
        "lists": len(results),
        "added": sum(r.get("added", 0) for r in results),
        "errors": sum(1 for r in results if not r.get("ok")),
        "dry_run": dry_run,
        "results": results,
    }


def run_import_lists() -> dict[str, Any]:
    """Loop body (also used by POST /api/system/loops/import_lists/run)."""
    return sync()


async def import_lists_loop() -> None:
    from ..services import intervals, loop_status

    while True:
        try:
            if intervals.is_enabled("import_lists"):
                started = time.time()
                summary = await asyncio.to_thread(run_import_lists)
                loop_status.record_run(
                    "import_lists",
                    started_at=started,
                    ok=summary["errors"] == 0,
                    message=f"added {summary['added']} from {summary['lists']} lists",
                    detail=summary,
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - keep the loop alive
            loop_status.record_run("import_lists", ok=False, message=str(e))

        delay = intervals.get_interval("import_lists")
        loop_status.schedule_next("import_lists", time.time() + delay)
        await asyncio.sleep(delay)
