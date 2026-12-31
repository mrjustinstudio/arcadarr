"""How numbered migrations run, on the test's own database: SQLite or
Postgres. (test_migrations.py upgrades a 0.11.0 SQLite file, which only a
SQLite install can have: no release shipped Postgres before migrations.)"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from arcadarr import db, migrations


@pytest.fixture
def game(client):
    return client.post("/api/games", json={"title": "Live Quest", "platform_slug": "snes"}).json()["id"]


def _title(game_id):
    with db.get_engine().connect() as conn:
        return conn.execute(text("SELECT title FROM game WHERE id = :i"), {"i": game_id}).scalar()


def test_new_migrations_run_once_and_in_order(game, monkeypatch):
    latest = migrations.latest_version()
    ran = []
    monkeypatch.setattr(
        migrations,
        "MIGRATIONS",
        [
            *migrations.MIGRATIONS,
            (latest + 1, "next", lambda conn: ran.append(latest + 1)),
            (latest + 2, "after", lambda conn: conn.execute(text("UPDATE game SET title = title || '!'"))),
        ],
    )
    db.init_db()
    db.init_db()
    assert ran == [latest + 1]
    assert _title(game) == "Live Quest!"
    assert migrations.current_version(db.get_engine()) == latest + 2


def test_a_failed_migration_is_rolled_back_and_not_recorded(game, monkeypatch):
    latest = migrations.latest_version()

    def boom(conn):
        conn.execute(text("UPDATE game SET title = 'half done'"))
        raise RuntimeError("boom")

    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, (latest + 1, "boom", boom)])
    with pytest.raises(RuntimeError):
        db.init_db()
    assert migrations.current_version(db.get_engine()) == latest
    assert _title(game) == "Live Quest"


def test_a_newer_database_is_refused_and_left_alone(game):
    with db.get_engine().begin() as conn:
        conn.execute(
            migrations.schema_migrations.insert().values(version=999, name="from the future", applied_at="x")
        )
    db.reset_engine()
    with pytest.raises(migrations.NewerSchemaError, match="newer Arcadarr"):
        db.init_db()
    assert migrations.current_version(db.get_engine()) == 999
    assert _title(game) == "Live Quest"
