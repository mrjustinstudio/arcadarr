"""Auto-grab and discovery loops should ignore games on disabled
platforms (``Platform.enabled = False``)."""

from __future__ import annotations


def test_eligible_games_skips_disabled_platform(client):
    from sqlalchemy import select

    from arcadarr.db import SessionLocal
    from arcadarr.models import Platform
    from arcadarr.services.grab_sweep import _eligible_games

    g = client.post(
        "/api/games", json={"title": "Mario 64", "platform_slug": "n64"},
    ).json()

    with SessionLocal() as s:
        rows = _eligible_games(s, cap=5)
        assert g["id"] in {r.id for r in rows}

    # Disable n64 platform.
    client.patch("/api/platforms/n64", json={"enabled": False})

    with SessionLocal() as s:
        rows = _eligible_games(s, cap=5)
        assert g["id"] not in {r.id for r in rows}

    # Re-enable; eligibility comes back.
    client.patch("/api/platforms/n64", json={"enabled": True})
    with SessionLocal() as s:
        rows = _eligible_games(s, cap=5)
        assert g["id"] in {r.id for r in rows}


def test_eligible_games_treats_null_enabled_as_enabled(client):
    """Pre-v0.7 installs may have NULL enabled. The filter must treat
    NULL as enabled so existing libraries don't silently stop grabbing."""
    from sqlalchemy import select

    from arcadarr.db import SessionLocal
    from arcadarr.models import Platform
    from arcadarr.services.grab_sweep import _eligible_games

    g = client.post(
        "/api/games", json={"title": "Mario 64", "platform_slug": "n64"},
    ).json()

    with SessionLocal() as s:
        p = s.scalar(select(Platform).where(Platform.slug == "n64"))
        p.enabled = None
        s.commit()
        rows = _eligible_games(s, cap=5)
        assert g["id"] in {r.id for r in rows}


def test_discovery_skips_disabled_platforms(client):
    from arcadarr.db import SessionLocal
    from arcadarr.services.discovery import _platforms_with_monitored_games

    client.post("/api/games", json={"title": "Mario 64", "platform_slug": "n64"})

    with SessionLocal() as s:
        slugs = {p.slug for p in _platforms_with_monitored_games(s)}
        assert "n64" in slugs

    client.patch("/api/platforms/n64", json={"enabled": False})

    with SessionLocal() as s:
        slugs = {p.slug for p in _platforms_with_monitored_games(s)}
        assert "n64" not in slugs
