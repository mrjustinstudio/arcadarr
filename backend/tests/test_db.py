"""Engine + session + migration tests."""

from __future__ import annotations

import pytest
from sqlalchemy import Column, String, Table, inspect, text

from arcadarr import db as db_module
from arcadarr.models import Base, Platform


def test_get_engine_is_singleton():
    a = db_module.get_engine()
    b = db_module.get_engine()
    assert a is b


def test_init_db_creates_tables():
    insp = inspect(db_module.get_engine())
    names = set(insp.get_table_names())
    assert {"platform", "game", "edition", "grab", "setting"}.issubset(names)


def test_session_round_trip():
    with db_module.SessionLocal() as s:
        p = Platform(slug="x", name="X", rom_extensions=[], folder_name="X")
        s.add(p)
        s.commit()
        assert s.query(Platform).count() == 1


@pytest.mark.requires_sqlite
def test_add_missing_column_adds_nullable(monkeypatch):
    """Drop a column out of the live schema and confirm
    ``_add_missing_columns`` re-adds it.

    SQLite-only: the test rebuilds the ``platform`` table to simulate
    an older schema (because pre-3.35 SQLite has no DROP COLUMN).
    Postgres rejects the rebuild because of the dependent FK from
    ``game.platform_id``; the migration logic itself is dialect-agnostic
    and gets exercised by every other test's per-test schema bootstrap.
    """
    engine = db_module.get_engine()

    with engine.begin() as conn:
        # Recreate platform table without ``manufacturer`` to simulate an
        # older schema. SQLite has no DROP COLUMN before 3.35, so we
        # rebuild the table.
        conn.execute(text("DROP TABLE IF EXISTS platform"))
        conn.execute(text(
            'CREATE TABLE platform (id INTEGER PRIMARY KEY, slug VARCHAR(64), '
            'name VARCHAR(128), folder_name VARCHAR(255))'
        ))

    insp = inspect(engine)
    cols_before = {c["name"] for c in insp.get_columns("platform")}
    assert "manufacturer" not in cols_before

    db_module._add_missing_columns(engine)

    insp = inspect(engine)
    cols_after = {c["name"] for c in insp.get_columns("platform")}
    assert "manufacturer" in cols_after
    assert "year_released" in cols_after


def test_add_missing_column_skips_existing():
    """Calling _add_missing_columns repeatedly is idempotent."""
    engine = db_module.get_engine()
    db_module._add_missing_columns(engine)
    db_module._add_missing_columns(engine)
    insp = inspect(engine)
    cols = [c["name"] for c in insp.get_columns("platform")]
    # No duplicates.
    assert len(cols) == len(set(cols))


def test_add_missing_column_skips_nonnullable(monkeypatch):
    """A NOT NULL column missing from the live schema is *not* auto-added —
    it requires explicit migration."""

    extra = Table(
        "needs_explicit",
        Base.metadata,
        Column("id", String(8), primary_key=True),
        Column("required", String(32), nullable=False),
        Column("optional", String(32), nullable=True),
    )

    engine = db_module.get_engine()
    try:
        with engine.begin() as conn:
            conn.execute(text(
                'CREATE TABLE needs_explicit (id VARCHAR(8) PRIMARY KEY)'
            ))

        db_module._add_missing_columns(engine)

        insp = inspect(engine)
        names = {c["name"] for c in insp.get_columns("needs_explicit")}
        assert "optional" in names
        assert "required" not in names
    finally:
        Base.metadata.remove(extra)
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS needs_explicit"))


def test_init_db_is_idempotent():
    db_module.init_db()
    db_module.init_db()
    insp = inspect(db_module.get_engine())
    assert "game" in insp.get_table_names()


def test_init_db_adds_index_missing_from_existing_table():
    """An index added to a model later reaches an existing database."""
    engine = db_module.get_engine()
    db_module.init_db()
    with engine.begin() as conn:
        conn.execute(text("DROP INDEX ix_edition_game_id"))
    assert "ix_edition_game_id" not in {ix["name"] for ix in inspect(engine).get_indexes("edition")}
    db_module.init_db()
    assert "ix_edition_game_id" in {ix["name"] for ix in inspect(engine).get_indexes("edition")}
