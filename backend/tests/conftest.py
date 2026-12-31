"""Shared pytest fixtures.

Each test gets a fresh, isolated SQLite DB rooted at a per-test ``tmp_path``.
``data_dir`` is monkeypatched onto ``config.settings`` and the cached
engine is reset before each test runs.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def pytest_configure(config):
    """Register custom markers used by SQLite-only suites."""
    config.addinivalue_line(
        "markers",
        "requires_sqlite: skip this test when ARCADARR_DATABASE_URL points at "
        "a non-SQLite engine. Use for tests that exercise SQLite-specific "
        "behaviour (online backup via sqlite3.Connection.backup, etc.).",
    )


def pytest_collection_modifyitems(config, items):
    """Auto-skip ``requires_sqlite`` tests when on a non-SQLite engine."""
    from arcadarr import config as arcadarr_config

    db_url = arcadarr_config.settings.database_url
    if not db_url or db_url.startswith("sqlite"):
        return
    skip = pytest.mark.skip(reason="SQLite-only test (database_url is non-SQLite)")
    for item in items:
        if "requires_sqlite" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    from arcadarr import config, db as db_module

    monkeypatch.setattr(config.settings, "data_dir", tmp_path)
    monkeypatch.setattr(config.settings, "library_dir", tmp_path / "library")
    # No IGDB box art lookups on their own: tests never reach IGDB.
    monkeypatch.setattr(config.settings, "box_art_auto", False)
    # Test ROMs are written a moment before a scan: don't wait for them to
    # "finish copying" (tests/test_library_folders.py checks that rule).
    from arcadarr.services import library_scan

    monkeypatch.setattr(library_scan, "STILL_COPYING_SECONDS", 0)
    monkeypatch.setattr(library_scan, "SETTLE_SECONDS", 0)
    (tmp_path / "library").mkdir()

    db_module.reset_engine()
    # On SQLite, each test gets a fresh on-disk database under the
    # per-test ``tmp_path``. On a shared Postgres instance (the CI
    # matrix uses one), drop the schema first so tests don't see
    # rows left over from the previous test.
    if config.settings.database_url and not config.settings.database_url.startswith("sqlite"):
        from arcadarr import migrations
        from arcadarr.models import Base

        engine = db_module.get_engine()
        Base.metadata.drop_all(engine)
        # The migrations' own table too, so every test starts as new as a
        # SQLite one: left behind, it said every migration had run, so folder
        # 1 was never made and the first page to read it added it, in a
        # transaction others then waited on (the Postgres job hung, Dec 30).
        migrations._meta.drop_all(engine)
    db_module.init_db()
    # Most tests act like an install from before 0.11, where sign-in is
    # off unless a test turns it on. A fresh install requires sign-in;
    # tests/test_signin_default.py clears this to check that.
    from arcadarr import runtime_config

    runtime_config.set_value("security.auth_required", "false")
    # Chosen on purpose here: the one-time "turn sign-in back on" is done.
    runtime_config.set_value("security.sign_in_back_on", "1")
    yield tmp_path
    # Notifications sent during the test finish before the next test drops
    # the tables: they read the channel settings, and on a shared Postgres
    # they read the next test's half-made database ("relation setting does
    # not exist"). The pool starts again on the next emit.
    from arcadarr.services import notifications

    notifications.shutdown()
    db_module.reset_engine()


@pytest.fixture
def session():
    from arcadarr import db as db_module

    with db_module.SessionLocal() as s:
        yield s


@pytest.fixture
def client():
    from arcadarr.main import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def sample_platform(session):
    """Return the SNES platform — seeded by lifespan or created fresh."""
    from sqlalchemy import select

    from arcadarr.models import Platform

    p = session.scalar(select(Platform).where(Platform.slug == "snes"))
    if p is None:
        p = Platform(
            slug="snes",
            name="Super Nintendo",
            short_name="SNES",
            manufacturer="Nintendo",
            year_released=1990,
            rom_extensions=[".sfc", ".smc"],
            folder_name="Nintendo - Super Nintendo Entertainment System",
        )
        session.add(p)
        session.commit()
    return p


@pytest.fixture
def sample_game(session, sample_platform):
    from arcadarr.models import Game

    g = Game(
        title="Chrono Trigger",
        slug="chrono-trigger",
        platform_id=sample_platform.id,
        publisher="Square",
    )
    session.add(g)
    session.commit()
    return g
