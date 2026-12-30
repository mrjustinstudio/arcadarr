"""Wanted: monitored games Arcadarr should look for.

- ``GET  /api/wanted``            Missing: monitored, no edition yet.
- ``GET  /api/wanted/cutoff``     Cutoff Unmet: monitored, best edition
  scores below its quality profile's cutoff (the upgrade list).
- ``POST /api/wanted/search-all`` search every game in a list (or the
  ids given) now, one a second, in the background.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Edition, Game
from ..words import tr
from .schemas import GameOut

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/wanted", tags=["wanted"])

# Seconds between games in Search All, as in the grab sweep.
SEARCH_PACING_SECONDS = 1.0

_search_lock = threading.Lock()
_search_state: dict = {"running": False}


def _session():
    with SessionLocal() as s:
        yield s


class CutoffGameOut(GameOut):
    best_score: int
    cutoff: int


class SearchAllIn(BaseModel):
    kind: Literal["missing", "cutoff"] = "missing"
    ids: list[int] | None = None


def _missing_query():
    has_edition = select(Edition.game_id).distinct()
    return (
        select(Game).where(Game.monitored.is_(True)).where(Game.id.not_in(has_edition)).order_by(Game.title)
    )


def cutoff_unmet(s: Session) -> list[tuple[Game, int, int]]:
    """(game, best score, cutoff) for monitored games whose best edition
    scores below their profile's cutoff, by title."""
    from ..services.grab_sweep import _resolve_profile

    best = dict(
        s.execute(
            select(Edition.game_id, func.max(func.coalesce(Edition.quality_score, 0))).group_by(
                Edition.game_id
            )
        ).all()
    )
    if not best:
        return []
    games = s.scalars(
        select(Game)
        .where(Game.monitored.is_(True))
        .where(Game.id.in_(select(Edition.game_id)))
        .order_by(Game.title)
    ).all()
    out = []
    for g in games:
        profile = _resolve_profile(s, g)
        cutoff = (profile.cutoff or 0) if profile is not None else 0
        if best[g.id] < cutoff:
            out.append((g, int(best[g.id]), int(cutoff)))
    return out


@router.get("", response_model=list[GameOut])
def list_wanted(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    s: Session = Depends(_session),
) -> list[GameOut]:
    stmt = _missing_query().offset(offset).limit(limit)
    return [GameOut.model_validate(g) for g in s.scalars(stmt).all()]


@router.get("/cutoff", response_model=list[CutoffGameOut])
def list_cutoff_unmet(
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    s: Session = Depends(_session),
) -> list[CutoffGameOut]:
    rows = cutoff_unmet(s)[offset : offset + limit]
    return [
        CutoffGameOut(**GameOut.model_validate(g).model_dump(), best_score=score, cutoff=cutoff)
        for g, score, cutoff in rows
    ]


def _run_search(ids: list[int], kind: str) -> None:
    from ..services import grab_sweep, loop_status

    started = time.time()
    try:
        summary = grab_sweep.run_grab_sweep(cap=len(ids), pacing_seconds=SEARCH_PACING_SECONDS, game_ids=ids)
        loop_status.record_run(
            "wanted_search",
            started_at=started,
            ok=True,
            message=f"searched {summary['considered']} ({kind}), grabbed {summary['grabbed']}",
            detail=summary,
        )
    except Exception as exc:  # noqa: BLE001 - reported on the Status page
        log.exception("Search all failed")
        loop_status.record_run("wanted_search", started_at=started, ok=False, message=str(exc))
    finally:
        with _search_lock:
            _search_state["running"] = False


@router.post("/search-all", status_code=202)
def search_all(body: SearchAllIn, s: Session = Depends(_session)) -> dict:
    """Search the games in Missing or Cutoff Unmet (or just ``ids``) now,
    one a second. Games with a grab in progress are skipped."""
    if body.ids is not None:
        ids = list(dict.fromkeys(body.ids))
    elif body.kind == "cutoff":
        ids = [g.id for g, _, _ in cutoff_unmet(s)]
    else:
        ids = list(s.scalars(_missing_query().with_only_columns(Game.id)).all())
    if not ids:
        return {"queued": 0}
    with _search_lock:
        if _search_state["running"]:
            raise HTTPException(
                status_code=409, detail=tr("A search is already running. Try again when it finishes.")
            )
        _search_state["running"] = True
    threading.Thread(target=_run_search, args=(ids, body.kind), name="wanted-search", daemon=True).start()
    return {"queued": len(ids)}


@router.get("/search-all")
def search_all_state() -> dict:
    from ..services import loop_status

    last = loop_status.last_run("wanted_search")
    return {
        "running": _search_state["running"],
        "last_message": last.message if last else None,
        "last_ok": last.ok if last else None,
    }
