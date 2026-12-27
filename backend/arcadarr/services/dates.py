"""Helpers for parsing partial-date strings from metadata providers.

Different providers spell release dates differently — IGDB returns a
unix timestamp, TheGamesDB returns ``YYYY-MM-DD`` strings, MobyGames
returns ``YYYY-MM-DD`` or ``YYYY``-only, ScreenScraper returns
``YYYY-MM-DD`` per region. ``parse_partial_date`` accepts whichever
shape the provider gave us and returns a ``datetime.date`` (using
January 1st as the day for year-only strings).
"""

from __future__ import annotations

from datetime import date, datetime


def parse_partial_date(value: object) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, int):
        # IGDB-style unix seconds.
        try:
            return datetime.fromtimestamp(value).date()
        except (OSError, OverflowError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    # Try a handful of common shapes in priority order.
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    if s.isdigit() and len(s) == 4:
        try:
            return date(int(s), 1, 1)
        except ValueError:
            return None
    # ISO with extra time component.
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        return None
