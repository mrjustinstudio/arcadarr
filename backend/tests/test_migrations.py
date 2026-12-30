"""Safe upgrades: a database made by v0.11.0 upgrades to the current schema,
numbered migrations run once and in order, and a newer database is refused.

tests/fixtures/arcadarr-v0.11.0.db was made by the v0.11.0 code
(commit ffc8f0a): init_db, the seeded platforms and quality profiles, two
games (one with a verified edition) and a library.template setting.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from arcadarr import config, db, migrations
from arcadarr.models import Base

pytestmark = pytest.mark.requires_sqlite

FIXTURE = Path(__file__).parent / "fixtures" / "arcadarr-v0.11.0.db"


@pytest.fixture
def v0110(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    shutil.copy(FIXTURE, data / "arcadarr.db")
    monkeypatch.setattr(config.settings, "data_dir", data)
    monkeypatch.setattr(config.settings, "library_dir", None)
    monkeypatch.setattr(config.settings, "box_art_auto", False)
    db.reset_engine()
    yield data
    db.reset_engine()


def test_fixture_is_from_before_migrations(v0110):
    engine = db.get_engine()
    assert not inspect(engine).has_table("schema_migrations")


def test_v0110_database_upgrades_to_current(v0110):
    db.init_db()
    engine = db.get_engine()
    assert migrations.current_version(engine) == migrations.latest_version()

    # Every table and column the current models have is there.
    insp = inspect(engine)
    for table in Base.metadata.tables.values():
        assert insp.has_table(table.name), table.name
        have = {c["name"] for c in insp.get_columns(table.name)}
        missing = {c.name for c in table.columns} - have
        assert not missing, (table.name, missing)

    # The data came through.
    with engine.connect() as conn:
        titles = {r[0] for r in conn.execute(text("SELECT title FROM game"))}
        assert titles == {"Fixture Quest", "Wanted Thing"}
        assert conn.execute(text("SELECT COUNT(*) FROM edition")).scalar() == 1
        assert (
            conn.execute(text("SELECT value FROM setting WHERE key='library.template'")).scalar()
            == "{platform_folder}/{title}{ext}"
        )

    # A second start changes nothing.
    db.reset_engine()
    db.init_db()
    assert [r["version"] for r in migrations.history(db.get_engine())] == [
        n for n, _, _ in migrations.MIGRATIONS
    ]


def test_upgraded_database_serves_the_app(v0110):
    from fastapi.testclient import TestClient

    from arcadarr import runtime_config
    from arcadarr.main import create_app

    db.init_db()
    # Sign-in off on purpose after the update (the one-time turn back on is done).
    runtime_config.set_value("security.auth_required", "false")
    runtime_config.set_value("security.sign_in_back_on", "1")
    with TestClient(create_app()) as c:
        games = c.get("/api/games").json()
        assert {g["title"] for g in games} == {"Fixture Quest", "Wanted Thing"}
        assert c.get("/api/system/health").json()["status"] == "ok"


def test_a_0110_database_with_sign_in_off_gets_it_back_on(v0110):
    from fastapi.testclient import TestClient

    from arcadarr import runtime_config
    from arcadarr.main import create_app

    db.init_db()
    runtime_config.set_value("security.auth_required", "false")  # as 0.11.0 could save it
    with TestClient(create_app()) as c:
        assert c.get("/api/games").status_code == 401


def test_migrations_run_once_and_in_order(v0110, monkeypatch):
    ran = []
    monkeypatch.setattr(
        migrations,
        "MIGRATIONS",
        [
            (1, "baseline", lambda conn: ran.append(1)),
            (2, "second", lambda conn: ran.append(2)),
            (3, "third", lambda conn: conn.execute(text("UPDATE game SET title = title || '!'"))),
        ],
    )
    db.init_db()
    db.init_db()
    assert ran == [1, 2]
    with db.get_engine().connect() as conn:
        assert conn.execute(text("SELECT title FROM game WHERE id = 1")).scalar() == "Fixture Quest!"


def test_failed_migration_is_not_recorded(v0110, monkeypatch):
    def boom(conn):
        conn.execute(text("UPDATE game SET title = 'half done'"))
        raise RuntimeError("boom")

    monkeypatch.setattr(migrations, "MIGRATIONS", [(1, "baseline", lambda c: None), (2, "boom", boom)])
    with pytest.raises(RuntimeError):
        db.init_db()
    engine = db.get_engine()
    assert migrations.current_version(engine) == 1
    with engine.connect() as conn:
        # Rolled back with the failed migration.
        assert "half done" not in {r[0] for r in conn.execute(text("SELECT title FROM game"))}


def test_newer_database_is_refused_and_left_alone(v0110):
    db.init_db()
    engine = db.get_engine()
    with engine.begin() as conn:
        conn.execute(
            migrations.schema_migrations.insert().values(version=999, name="from the future", applied_at="x")
        )
    db.reset_engine()
    with pytest.raises(migrations.NewerSchemaError, match="newer Arcadarr"):
        db.init_db()


def test_restore_refuses_a_backup_from_a_newer_version(client, isolated_data_dir):
    import gzip

    from arcadarr.services import backup

    engine = db.get_engine()
    with engine.begin() as conn:
        conn.execute(migrations.schema_migrations.insert().values(version=999, name="future", applied_at="x"))
    blob = gzip.compress((isolated_data_dir / "arcadarr.db").read_bytes())
    with engine.begin() as conn:
        conn.execute(
            migrations.schema_migrations.delete().where(migrations.schema_migrations.c.version == 999)
        )
    res = client.post(
        "/api/system/backups/restore-upload",
        files={"file": ("future.db.gz", blob, "application/octet-stream")},
        data={"confirm": "true"},
    )
    assert res.status_code == 400
    assert "newer Arcadarr" in res.json()["detail"]
    assert migrations.current_version(db.get_engine()) == migrations.latest_version()
    assert backup.list_backups() == []  # refused before the safety backup
