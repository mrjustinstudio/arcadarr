"""Search less often for games that keep coming up empty.

The grab sweep used to take the first few wanted games by id on every run. If
those had no release on any indexer, the same games were searched forever and
no other game was ever searched, while the indexers' daily search limits ran
down.

Now each game remembers when it was last searched and how many searches in a
row found nothing. The wait before its next automatic search grows with each
miss: 0, 1, 3, 6, 12, then 24 hours (capped by the
``grab.search_backoff_max_hours`` setting; 0 turns the back-off off). The sweep
searches never-searched games first, then the ones searched longest ago.
A game whose download failed is made due again right away.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

from .. import runtime_config

SETTING_KEY = "grab.search_backoff_max_hours"
STEPS_HOURS = (0, 1, 3, 6, 12, 24)
MAX_HOURS_DEFAULT = 24


def max_hours() -> int:
    raw = runtime_config.get_with_fallback(SETTING_KEY, MAX_HOURS_DEFAULT)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return MAX_HOURS_DEFAULT
    return max(0, min(value, 720))


def wait_hours(misses: int, cap: int | None = None) -> int:
    """Hours to wait after ``misses`` empty searches in a row."""
    cap = max_hours() if cap is None else cap
    if cap <= 0 or misses <= 0:
        return 0
    step = STEPS_HOURS[min(misses, len(STEPS_HOURS) - 1)]
    if misses >= len(STEPS_HOURS):
        step = max(step, cap)
    return min(step, cap)


def is_due(game, now: datetime, cap: int | None = None) -> bool:
    last = getattr(game, "last_searched_at", None)
    if last is None:
        return True
    return now - last >= timedelta(hours=wait_hours(game.search_misses or 0, cap))


def pick_due(games: Sequence, limit: int, now: datetime) -> list:
    """The games whose wait is over: never searched first, then the one searched
    longest ago; ties keep the incoming order. At most ``limit``."""
    cap = max_hours()
    due = []
    for order, game in enumerate(games):
        if not is_due(game, now, cap):
            continue
        last = game.last_searched_at
        due.append(((0 if last is None else 1, last or datetime.min, order), game))
    due.sort(key=lambda pair: pair[0])
    return [game for _, game in due[:limit]]


def record(game, found: bool | None, now: datetime) -> None:
    """Note a search. ``found`` True resets the misses, False adds one, None
    (the search itself failed, e.g. Prowlarr down) only stamps the time.
    Caller commits."""
    game.last_searched_at = now
    if found is True:
        game.search_misses = 0
    elif found is False:
        game.search_misses = (game.search_misses or 0) + 1


def reset(game) -> None:
    """Make the game due again right away (e.g. its download failed)."""
    game.last_searched_at = None
    game.search_misses = 0
