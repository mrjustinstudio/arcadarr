"""RetroAchievements API endpoints — read-only integration probes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..integrations import retroachievements as ra

router = APIRouter(prefix="/api/retroachievements", tags=["retroachievements"])


@router.get("/status")
def status() -> dict:
    return {
        "configured": ra.is_configured(),
    }


@router.post("/test")
def test() -> dict:
    """Validate the operator's API key + username pair without
    fetching anything heavy."""
    result = ra.username_validate()
    return {
        "ok": result.ok,
        "detail": result.detail,
        "username": result.username,
    }


@router.get("/games/{ra_game_id}")
def get_game(ra_game_id: int) -> dict:
    if not ra.is_configured():
        raise HTTPException(
            status_code=400,
            detail="Configure RetroAchievements in Settings → Integrations.",
        )
    summary = ra.game_summary(ra_game_id)
    if summary is None:
        raise HTTPException(status_code=502, detail="RetroAchievements upstream error.")
    return {
        "game_id": summary.game_id,
        "title": summary.title,
        "total_achievements": summary.total_achievements,
        "earned": summary.earned,
        "earned_hardcore": summary.earned_hardcore,
        "points_total": summary.points_total,
        "points_earned": summary.points_earned,
    }
