"""First-run seeding of platforms and quality profiles.

Both seeders are idempotent — they detect "already seeded" and skip.
``seed_platforms`` also patches missing ``category`` values onto
existing rows so older installs migrate forward without losing data.
"""

from __future__ import annotations

from sqlalchemy import select

from ..db import SessionLocal
from ..models import Platform, QualityProfile
from ..organize.platforms import PLATFORMS


def seed_platforms() -> int:
    """Insert seed platforms when the table is empty; on an existing
    install, add any system the seed list gained since (there is no way to
    delete one, only to disable it). Backfills the ``category`` column on
    rows that pre-date it. Returns rows added."""
    inserted = 0
    with SessionLocal() as s:
        existing = {p.slug: p for p in s.scalars(select(Platform)).all()}

        if not existing:
            for p in PLATFORMS:
                s.add(_to_row(p))
                inserted += 1
        else:
            # Backfill category onto existing rows.
            seed_by_slug = {p.slug: p for p in PLATFORMS}
            for slug, row in existing.items():
                if row.category is None and slug in seed_by_slug:
                    row.category = seed_by_slug[slug].category
            for p in PLATFORMS:
                if p.slug not in existing:
                    s.add(_to_row(p))
                    inserted += 1

        s.commit()
    return inserted


def seed_quality_profiles() -> int:
    """Insert a default profile when none exist. Returns rows added."""
    with SessionLocal() as s:
        if s.scalar(select(QualityProfile).limit(1)) is not None:
            return 0
        s.add(
            QualityProfile(
                name="Default",
                is_default=True,
                categories=["home_console", "handheld", "arcade", "pc", "computer", "other"],
                region_order=["USA", "Europe", "Japan", "World"],
                require_verified=False,
                cutoff=0,
                reject_regex=[r"\(Beta\)", r"\(Demo\)", r"\(Proto\)", r"\(Sample\)"],
                prefer_regex=[r"\(No-Intro\)", r"\(Redump\)"],
            )
        )
        s.commit()
    return 1


def _to_row(p) -> Platform:
    return Platform(
        slug=p.slug,
        name=p.name,
        short_name=p.short_name,
        manufacturer=p.manufacturer,
        year_released=p.year_released,
        rom_extensions=p.rom_extensions,
        folder_name=p.folder_name,
        region_priority=p.region_priority,
        category=p.category,
    )
