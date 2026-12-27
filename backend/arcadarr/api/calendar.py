"""Release-date calendar.

- ``GET /api/calendar`` — JSON list of upcoming releases inside a window.
- ``GET /api/calendar/feed.ics`` — RFC 5545 calendar feed for clients
  that subscribe (Google / Apple Calendar / etc).

We never include games without a ``release_date``. The window defaults
to a 90-day forward look but operators can request a wider range.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Game, Platform

router = APIRouter(prefix="/api/calendar", tags=["calendar"])

ICS_CALENDAR_NAME = "Arcadarr — upcoming releases"


def _session():
    with SessionLocal() as s:
        yield s


class CalendarItem(BaseModel):
    game_id: int
    title: str
    platform_slug: str | None = None
    platform_short_name: str | None = None
    release_date: date


def _list_window(s: Session, *, days_ahead: int, days_back: int) -> list[tuple[Game, Platform]]:
    today = date.today()
    start = today - timedelta(days=days_back)
    end = today + timedelta(days=days_ahead)
    rows = s.execute(
        select(Game, Platform)
        .join(Platform, Game.platform_id == Platform.id)
        .where(Game.release_date.is_not(None))
        .where(Game.release_date >= start)
        .where(Game.release_date <= end)
        .order_by(Game.release_date)
    ).all()
    return list(rows)


@router.get("", response_model=list[CalendarItem])
def list_calendar(
    days_ahead: int = Query(default=90, ge=1, le=730),
    days_back: int = Query(default=14, ge=0, le=365),
    s: Session = Depends(_session),
) -> list[CalendarItem]:
    rows = _list_window(s, days_ahead=days_ahead, days_back=days_back)
    return [
        CalendarItem(
            game_id=g.id,
            title=g.title,
            platform_slug=p.slug,
            platform_short_name=p.short_name,
            release_date=g.release_date,
        )
        for g, p in rows
    ]


@router.get("/feed.ics", response_class=PlainTextResponse)
def ics_feed(
    days_ahead: int = Query(default=365, ge=1, le=730),
    days_back: int = Query(default=30, ge=0, le=365),
    s: Session = Depends(_session),
) -> PlainTextResponse:
    rows = _list_window(s, days_ahead=days_ahead, days_back=days_back)
    body = _render_ics(rows)
    return PlainTextResponse(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="arcadarr.ics"'},
    )


def _render_ics(rows: list[tuple[Game, Platform]]) -> str:
    """Build a minimal Logiqx-free ICS string. We escape commas /
    semicolons / newlines as required by RFC 5545."""
    now_stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Arcadarr//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(ICS_CALENDAR_NAME)}",
    ]
    for game, platform in rows:
        date_str = game.release_date.strftime("%Y%m%d")
        next_day = (game.release_date + timedelta(days=1)).strftime("%Y%m%d")
        platform_label = platform.short_name or platform.slug or "Unknown"
        summary = f"{game.title} ({platform_label})"
        description = f"Platform: {platform_label}\\nPublisher: {game.publisher or '—'}"
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:arcadarr-game-{game.id}@arcadarr.local",
                f"DTSTAMP:{now_stamp}",
                f"DTSTART;VALUE=DATE:{date_str}",
                f"DTEND;VALUE=DATE:{next_day}",
                f"SUMMARY:{_escape(summary)}",
                f"DESCRIPTION:{_escape(description)}",
                "TRANSP:TRANSPARENT",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def _escape(value: str) -> str:
    """Escape backslashes, commas, semicolons, and newlines per RFC 5545."""
    return value.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")
