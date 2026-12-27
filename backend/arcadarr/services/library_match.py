"""Find the library's copy of a metadata candidate.

A candidate is one game on one platform. It matches a library game on the
same platform with the same provider id, or else the same title (case
ignored). Read-only: nothing here touches library files.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Game, Platform

PROVIDER_COLUMN = {
    "igdb": Game.igdb_id,
    "thegamesdb": Game.thegamesdb_id,
    "mobygames": Game.mobygames_id,
    "screenscraper": Game.screenscraper_id,
}


def match(s: Session, provider: str, provider_id: str, platform_slug: str | None, title: str) -> Game | None:
    if not platform_slug:
        return None
    platform = s.scalar(select(Platform).where(Platform.slug == platform_slug))
    if platform is None:
        return None
    column = PROVIDER_COLUMN.get(provider)
    if column is not None:
        try:
            pid = int(provider_id)
        except (TypeError, ValueError):
            pid = None
        if pid is not None:
            game = s.scalar(select(Game).where(Game.platform_id == platform.id, column == pid).limit(1))
            if game is not None:
                return game
    return s.scalar(
        select(Game).where(Game.platform_id == platform.id, func.lower(Game.title) == title.lower()).limit(1)
    )


def annotate(s: Session, out) -> None:
    """Fill a GameCandidateOut's game_* fields from the library."""
    game = match(s, out.provider, out.provider_id, out.platform_slug, out.title)
    if game is not None:
        out.game_id = game.id
        out.game_status = game.status
        out.game_monitored = game.monitored
