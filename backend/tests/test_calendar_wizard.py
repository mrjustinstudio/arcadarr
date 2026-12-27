"""Calendar list + ICS feed + wizard endpoints."""

from __future__ import annotations

from datetime import date, timedelta

import pytest


@pytest.fixture
def upcoming_games(client):
    """Seed three games — one in the future, one today, one in the past."""
    today = date.today()

    def _add(title, days, platform="n64"):
        g = client.post("/api/games", json={"title": title, "platform_slug": platform}).json()
        # patch release_date directly on the row since the API doesn't
        # expose it for write yet.
        from arcadarr.db import SessionLocal
        from arcadarr.models import Game

        with SessionLocal() as s:
            row = s.get(Game, g["id"])
            row.release_date = today + timedelta(days=days)
            s.commit()
        return g

    return {
        "future": _add("Future Game", 30),
        "today": _add("Today Game", 0, platform="snes"),
        "past": _add("Past Game", -10),
    }


# ---------- calendar list ----------


def test_calendar_default_window_includes_today_and_future(client, upcoming_games):
    body = client.get("/api/calendar").json()
    titles = {item["title"] for item in body}
    assert "Future Game" in titles
    assert "Today Game" in titles
    # past_game default days_back=14, so still included.
    assert "Past Game" in titles


def test_calendar_excludes_far_past_with_zero_days_back(client, upcoming_games):
    body = client.get("/api/calendar?days_back=0").json()
    titles = {item["title"] for item in body}
    assert "Past Game" not in titles
    assert "Future Game" in titles


def test_calendar_returns_platform_short_name(client, upcoming_games):
    body = client.get("/api/calendar").json()
    snes = next(i for i in body if i["title"] == "Today Game")
    assert snes["platform_short_name"] == "SNES"
    assert snes["platform_slug"] == "snes"


def test_calendar_excludes_games_without_release_date(client):
    client.post("/api/games", json={"title": "No Date", "platform_slug": "n64"})
    body = client.get("/api/calendar").json()
    assert all(item["title"] != "No Date" for item in body)


# ---------- ICS feed ----------


def test_ics_feed_renders_valid_calendar(client, upcoming_games):
    res = client.get("/api/calendar/feed.ics")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/calendar")

    body = res.text
    assert body.startswith("BEGIN:VCALENDAR")
    assert "PRODID:-//Arcadarr//EN" in body
    assert "BEGIN:VEVENT" in body
    assert "SUMMARY:Future Game" in body
    assert body.rstrip().endswith("END:VCALENDAR")


def test_ics_uses_crlf_line_endings(client, upcoming_games):
    res = client.get("/api/calendar/feed.ics")
    assert "\r\n" in res.text


def test_ics_escapes_special_chars(client):
    """Ensure RFC 5545 escaping for commas / semicolons / backslashes."""
    g = client.post(
        "/api/games", json={"title": "Game; with: chars, here", "platform_slug": "n64"}
    ).json()
    from arcadarr.db import SessionLocal
    from arcadarr.models import Game

    with SessionLocal() as s:
        row = s.get(Game, g["id"])
        row.release_date = date.today() + timedelta(days=1)
        s.commit()

    body = client.get("/api/calendar/feed.ics").text
    # Both ; and , should be backslash-escaped in the SUMMARY line.
    assert r"\;" in body
    assert r"\," in body


def test_ics_includes_dtstamp(client, upcoming_games):
    body = client.get("/api/calendar/feed.ics").text
    assert "DTSTAMP:" in body


# ---------- wizard ----------


def test_wizard_presets_lists_known_profiles(client):
    rows = client.get("/api/system/wizard/presets").json()
    ids = {p["id"] for p in rows}
    assert {"no-intro", "retroid-pocket", "retropie", "mister", "custom"}.issubset(ids)


def test_wizard_state_starts_incomplete(client):
    res = client.get("/api/system/wizard/state").json()
    assert res["completed"] is False
    assert res["completed_at"] is None


def test_wizard_complete_applies_template_and_marks_done(client):
    client.post(
        "/api/system/wizard/complete",
        json={"profile_id": "retroid-pocket", "library_root": "/library/retroid"},
    )
    state = client.get("/api/system/wizard/state").json()
    assert state["completed"] is True
    assert state["completed_at"]

    settings = client.get("/api/settings").json()
    assert settings["values"]["library.template"] == "{platform_folder}/{title}{ext}"
    assert settings["values"]["library.root"] == "/library/retroid"


def test_wizard_complete_with_custom_does_not_overwrite_template(client):
    """``custom`` has an empty template — wizard shouldn't clobber an
    existing template just because the operator chose Custom."""
    client.put("/api/settings", json={"values": {"library.template": "{title}{ext}"}})
    client.post("/api/system/wizard/complete", json={"profile_id": "custom"})
    settings = client.get("/api/settings").json()
    assert settings["values"]["library.template"] == "{title}{ext}"


def test_wizard_reset_clears_state(client):
    client.post("/api/system/wizard/complete", json={"profile_id": "no-intro"})
    assert client.get("/api/system/wizard/state").json()["completed"] is True
    client.post("/api/system/wizard/reset")
    assert client.get("/api/system/wizard/state").json()["completed"] is False
