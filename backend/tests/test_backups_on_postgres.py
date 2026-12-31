"""What backups do on Postgres. Arcadarr backs up only its own SQLite file;
Postgres is backed up with pg_dump. Nothing may look like a backup was made
when none was. These run for real on the Postgres job, and on SQLite with the
database address made to look like Postgres's (the engine is already open)."""

from __future__ import annotations

import gzip
import logging

import pytest

from arcadarr.config import settings
from arcadarr.services import backup


@pytest.fixture
def on_postgres(client, monkeypatch):
    if not backup.external_database():
        monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://arcadarr@db.invalid/arcadarr")
    return client


def _old_sqlite_copy():
    """A copy left from before the move to Postgres."""
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    name = "arcadarr-20261227T190000Z-v0.11.0.db.gz"
    (settings.backups_dir / name).write_bytes(gzip.compress(b"SQLite format 3\x00" + b"\x00" * 100))
    return name


def test_a_backup_run_says_none_was_made(on_postgres):
    summary = backup.run_backup()
    assert summary["skipped"] and summary["path"] is None
    assert backup.summary_words(summary) == backup.NO_BACKUP_ON_POSTGRES
    assert "pg_dump" in backup.NO_BACKUP_ON_POSTGRES


def test_back_up_now_is_refused_in_words(on_postgres):
    r = on_postgres.post("/api/system/backups")
    assert r.status_code == 400
    assert "pg_dump" in r.json()["detail"]


def test_the_scheduled_job_run_by_hand_says_no_backup(on_postgres):
    r = on_postgres.post("/api/system/loops/backup/run")
    assert r.status_code == 200, r.text
    assert "no backup made" in r.json()["message"]
    assert "bytes" not in r.json()["message"]


def test_restore_is_refused_and_takes_no_safety_copy(on_postgres):
    name = _old_sqlite_copy()
    before = {p.name for p in settings.backups_dir.iterdir()}
    r = on_postgres.post(f"/api/system/backups/{name}/restore", json={"confirm": True})
    assert r.status_code == 400
    assert "pg_dump" in r.json()["detail"]
    assert {p.name for p in settings.backups_dir.iterdir()} == before


def test_status_shows_no_last_backup_even_with_old_sqlite_copies(on_postgres):
    _old_sqlite_copy()
    body = on_postgres.get("/api/system/status").json()
    assert body["last_backup"] is None
    assert body["database"]["path"] is None
    overview = on_postgres.get("/api/system/backups").json()
    assert overview["external_database"] is True
    assert len(overview["backups"]) == 1  # still listed (and downloadable); the page says what it is


def test_the_updates_page_is_told(on_postgres):
    assert on_postgres.get("/api/system/update/releases").json()["external_database"] is True


def test_the_cli_says_the_backup_was_skipped(on_postgres, capsys):
    from arcadarr import cli

    assert cli.dispatch(["backup"]) == 0
    out = capsys.readouterr().out
    assert "skipped" in out and "Wrote" not in out


def test_an_upgrade_goes_ahead_without_a_backup_and_says_so(on_postgres, monkeypatch, caplog):
    from arcadarr import db

    monkeypatch.setattr(db, "_has_data", lambda engine: True)
    monkeypatch.setattr(db, "_stored_version", lambda engine: "0.0.1")
    with caplog.at_level(logging.WARNING, logger="arcadarr"):
        assert db._backup_before_upgrade(db.get_engine(), 0) is None
    assert "without a backup" in caplog.text
    assert not list(settings.backups_dir.glob("*before*")) if settings.backups_dir.exists() else True
