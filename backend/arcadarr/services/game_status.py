"""Single source of truth for ``Game.status``.

Always call ``recompute(game)`` after mutating ``monitored``, ``Grabs``,
or ``Editions``. Never set ``Game.status`` directly in business logic.

The lifecycle:

    wanted → grabbing → downloading → importing → owned
                                                  ↓
                                        (upgrade path if below cutoff)

This module is the only place that resolves the lifecycle. Callers pass
in a ``Game`` row that has its ``editions`` and ``grabs`` relationships
populated (or pass an open session via ``session=``) and we mutate
``game.status`` in place. We don't commit — that's the caller's
responsibility, so a single transaction can update multiple games.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Edition, Game, GameStatus, Grab, GrabStatus


def recompute(game: Game, *, session: Session | None = None) -> GameStatus:
    """Derive ``game.status`` from current state and assign it in place.

    Order of precedence (highest wins):

    1. ``monitored=False`` → ``UNMONITORED``
    2. Any active Grab in ``IMPORTING`` → ``IMPORTING``
    3. Any active Grab in ``DOWNLOADING`` → ``DOWNLOADING``
    4. Any active Grab in ``GRABBED`` → ``GRABBING``
    5. At least one Edition exists → ``OWNED``
    6. Otherwise → ``WANTED``

    Returns the new status. Does not commit.
    """
    if not game.monitored:
        new_status = GameStatus.UNMONITORED
    else:
        active_grabs = _active_grab_states(game, session)
        if GrabStatus.IMPORTING in active_grabs:
            new_status = GameStatus.IMPORTING
        elif GrabStatus.DOWNLOADING in active_grabs:
            new_status = GameStatus.DOWNLOADING
        elif GrabStatus.GRABBED in active_grabs:
            new_status = GameStatus.GRABBING
        elif _has_any_edition(game, session):
            new_status = GameStatus.OWNED
        else:
            new_status = GameStatus.WANTED

    game.status = new_status
    return new_status


def _active_grab_states(game: Game, session: Session | None) -> set[GrabStatus]:
    """Collect the statuses of every Grab currently associated with the
    game. We tolerate either a session-attached relationship load or a
    fresh DB query when an explicit session is passed."""
    if session is not None:
        rows = session.scalars(select(Grab.status).where(Grab.game_id == game.id)).all()
        return {GrabStatus(r) if not isinstance(r, GrabStatus) else r for r in rows}
    # Detached / preloaded relationship case.
    return {g.status for g in (game.grabs or [])}


def _has_any_edition(game: Game, session: Session | None) -> bool:
    if session is not None:
        return session.scalar(select(Edition.id).where(Edition.game_id == game.id).limit(1)) is not None
    return bool(game.editions)
