"""Platform seed — first run inserts, subsequent runs are no-ops."""

from __future__ import annotations

from sqlalchemy import select

from arcadarr.models import Platform
from arcadarr.organize.platforms import PLATFORMS
from arcadarr.services.seed import seed_platforms


def test_seed_inserts_when_empty(session):
    inserted = seed_platforms()
    assert inserted == len(PLATFORMS)
    assert session.query(Platform).count() == len(PLATFORMS)


def test_seed_is_no_op_when_table_has_rows(session):
    # First call seeds.
    seed_platforms()
    count = session.query(Platform).count()
    # Second call returns 0 and doesn't duplicate rows.
    inserted = seed_platforms()
    assert inserted == 0
    assert session.query(Platform).count() == count


def test_seed_creates_known_slugs(session):
    seed_platforms()
    slugs = {row[0] for row in session.execute(select(Platform.slug)).all()}
    for required in {"nes", "snes", "n64", "ps1", "arcade"}:
        assert required in slugs


def test_seed_runs_via_lifespan(client, session):
    # Lifespan runs seed_platforms; the SNES row should exist.
    p = session.scalar(select(Platform).where(Platform.slug == "snes"))
    assert p is not None
    assert p.short_name == "SNES"


def test_seed_adds_systems_new_to_an_existing_install(session):
    seed_platforms()
    session.query(Platform).filter(Platform.slug.in_(["vectrex", "atarist"])).delete()
    session.commit()
    assert seed_platforms() == 2
    slugs = {row[0] for row in session.execute(select(Platform.slug)).all()}
    assert {"vectrex", "atarist", "32x", "scummvm"} <= slugs
    assert seed_platforms() == 0
