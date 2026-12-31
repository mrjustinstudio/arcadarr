"""A backup before every database upgrade, and the page shown when the
database can't be opened (DESIGN-RULES A7.5)."""

from __future__ import annotations

import gzip
import shutil
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from arcadarr import __version__, config, db, migrations
from arcadarr.services import backup

# Most of these copy the SQLite file a 0.11.0 install left, or the backup
# Arcadarr makes of it. The newer-database page, its headers and the stop
# for other commands don't: they run on Postgres too.

FIXTURE = Path(__file__).parent / "fixtures" / "arcadarr-v0.11.0.db"


@pytest.fixture
def v0110(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    shutil.copy(FIXTURE, data / "arcadarr.db")
    monkeypatch.setattr(config.settings, "data_dir", data)
    monkeypatch.setattr(config.settings, "library_dir", None)
    db.reset_engine()
    yield data
    db.reset_engine()


def _tables_in(gz: Path) -> set[str]:
    raw = gzip.decompress(gz.read_bytes())
    tmp = gz.with_suffix(".check.db")
    tmp.write_bytes(raw)
    con = sqlite3.connect(tmp)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()
        tmp.unlink()


def _stored_version() -> str | None:
    return db._stored_version(db.get_engine())


@pytest.mark.requires_sqlite
def test_upgrade_backs_up_the_old_database_first(v0110):
    db.init_db()
    rows = backup.list_backups()
    assert len(rows) == 1
    row = rows[0]
    # The fixture predates the stored version, so only the new one is named.
    assert row["name"].endswith(f"-before-{__version__}.db.gz")
    assert row["before_upgrade_to"] == __version__
    assert row["version"] is None
    # It holds the database as it was: no schema_migrations yet.
    assert "schema_migrations" not in _tables_in(Path(row["path"]))
    assert _stored_version() == __version__


@pytest.mark.requires_sqlite
def test_a_restart_takes_no_backup(v0110):
    db.init_db()
    db.reset_engine()
    db.init_db()
    assert len(backup.list_backups()) == 1


@pytest.mark.requires_sqlite
def test_a_new_version_backs_up_even_without_migrations(v0110):
    db.init_db()
    with db.get_engine().begin() as conn:
        conn.execute(text("UPDATE setting SET value = '0.10.5' WHERE key = 'app.last_version'"))
    db.reset_engine()
    db.init_db()
    names = [r["name"] for r in backup.list_backups()]
    assert any(n.endswith(f"-v0.10.5-before-{__version__}.db.gz") for n in names)
    assert _stored_version() == __version__


def test_a_brand_new_database_takes_no_backup():
    # conftest already made a fresh database with init_db.
    assert backup.list_backups() == []
    assert _stored_version() == __version__


@pytest.mark.requires_sqlite
def test_no_backup_means_no_upgrade(v0110, monkeypatch):
    def full_disk(**kw):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(backup, "run_backup", full_disk)
    with pytest.raises(migrations.UpgradeBackupError) as err:
        db.init_db()
    assert "No space left" in str(err.value)
    assert "No space left" not in err.value.public_detail()
    # Nothing changed.
    insp = inspect(db.get_engine())
    assert not insp.has_table("schema_migrations") or migrations.current_version(db.get_engine()) == 0
    assert _stored_version() is None


@pytest.mark.requires_sqlite
def test_a_failed_upgrade_names_the_backup(v0110, monkeypatch):
    def boom(conn):
        raise RuntimeError("boom")

    monkeypatch.setattr(migrations, "MIGRATIONS", [(1, "baseline", lambda c: None), (2, "boom", boom)])
    with pytest.raises(migrations.UpgradeFailedError) as err:
        db.init_db()
    name = backup.list_backups()[0]["name"]
    assert err.value.backup_name == name
    assert name in err.value.public_detail()
    assert "boom" not in err.value.public_detail()
    assert _stored_version() is None  # the next start tries again, with a new backup


@pytest.mark.requires_sqlite
def test_regular_and_before_upgrade_backups_rotate_apart(monkeypatch):
    monkeypatch.setattr(backup, "KEEP", 2)
    monkeypatch.setattr(backup, "KEEP_BEFORE_UPGRADE", 1)
    for old in ("0.9.0", "0.10.0"):
        backup.run_backup(before_upgrade_from=old)
    for _ in range(3):
        backup.run_backup()
    rows = backup.list_backups()
    upgrade = [r for r in rows if r["before_upgrade_to"]]
    regular = [r for r in rows if not r["before_upgrade_to"]]
    assert [r["name"].split("-v")[1] for r in upgrade] == [f"0.10.0-before-{__version__}.db.gz"]
    assert len(regular) == 2


@pytest.mark.requires_sqlite
def test_before_upgrade_backups_skip_the_webhook(monkeypatch):
    sent = []
    monkeypatch.setattr(backup, "_post_to_webhook", lambda target: sent.append(target) or True)
    assert backup.run_backup(before_upgrade_from="0.10.0")["webhook_ok"] is False
    assert sent == []


# ---------- the problem page ----------


def _make_newer(data_dir: Path) -> None:
    engine = db.get_engine()
    with engine.begin() as conn:
        conn.execute(
            migrations.schema_migrations.insert().values(version=999, name="from the future", applied_at="x")
        )
    db.reset_engine()


def test_a_newer_database_shows_the_problem_page(isolated_data_dir):
    from fastapi.testclient import TestClient

    from arcadarr.main import create_app

    _make_newer(isolated_data_dir)
    sqlite_file = isolated_data_dir / "arcadarr.db"
    before = sqlite_file.read_bytes() if not backup.external_database() else None
    with TestClient(create_app()) as c:
        page = c.get("/games")
        assert page.status_code == 503
        assert "This database is from a newer Arcadarr" in page.text
        assert "arcadarr restore" in page.text
        assert str(isolated_data_dir) not in page.text

        health = c.get("/api/system/health")
        assert health.status_code == 503
        assert health.json()["status"] == "error"
        assert health.json()["problem"] == "newer_database"

        api = c.get("/api/games")
        assert api.status_code == 503
        assert "newer Arcadarr" in api.json()["detail"]
    # Left exactly as it was (on Postgres: still marked as the newer one's).
    if before is not None:
        assert sqlite_file.read_bytes() == before
    assert migrations.current_version(db.get_engine()) == 999


def test_problem_page_escapes_and_hides_detail():
    from arcadarr.startup_problem import render_page

    err = migrations.UpgradeFailedError("<script>C:\\Users\\someone</script>")
    err.backup_name = "arcadarr-x-before-1.0.0.db.gz"
    page = render_page(err)
    assert "<script>" not in page
    assert "someone" not in page
    assert "arcadarr-x-before-1.0.0.db.gz" in page


@pytest.mark.requires_sqlite
def test_restore_works_on_a_newer_database(isolated_data_dir, capsys):
    from arcadarr import cli

    good = Path(backup.run_backup()["path"])
    _make_newer(isolated_data_dir)
    assert cli.dispatch(["restore", str(good), "--yes"]) == 0
    db.reset_engine()
    assert migrations.current_version(db.get_engine()) == migrations.latest_version()
    # The newer database is kept as the restore's safety backup.
    assert len(backup.list_backups()) == 2


def test_other_commands_stop_with_the_reason(isolated_data_dir, capsys):
    from arcadarr import cli

    _make_newer(isolated_data_dir)
    with pytest.raises(SystemExit):
        cli.dispatch(["backup"])
    assert "newer Arcadarr" in capsys.readouterr().err


@pytest.mark.requires_sqlite
def test_restarts_after_a_failed_upgrade_keep_the_first_backup(v0110, monkeypatch):
    def boom(conn):
        raise RuntimeError("boom")

    monkeypatch.setattr(migrations, "MIGRATIONS", [(1, "baseline", lambda c: None), (2, "boom", boom)])
    names = []
    for _ in range(4):
        db.reset_engine()
        with pytest.raises(migrations.UpgradeFailedError) as err:
            db.init_db()
        names.append(err.value.backup_name)
    assert len(set(names)) == 1
    assert [r["name"] for r in backup.list_backups()] == names[:1]


@pytest.mark.requires_sqlite
def test_restore_that_cant_upgrade_leaves_the_database_alone(isolated_data_dir, monkeypatch):
    from arcadarr import runtime_config

    # A backup whose database was last opened by an older Arcadarr.
    runtime_config.set_value(db.LAST_VERSION_KEY, "0.9.0")
    blob = Path(backup.run_backup()["path"]).read_bytes()
    runtime_config.set_value(db.LAST_VERSION_KEY, __version__)
    runtime_config.set_value("marker", "live")

    real = backup.run_backup

    def no_room_for_upgrade_backups(before_upgrade_from=None):
        if before_upgrade_from is not None:
            raise OSError(28, "No space left on device")
        return real()

    monkeypatch.setattr(backup, "run_backup", no_room_for_upgrade_backups)
    with pytest.raises(backup.RestoreError, match="The database is as it was"):
        backup.restore_bytes(blob)
    db.reset_engine()
    assert runtime_config.get_with_fallback("marker") == "live"
    assert db._stored_version(db.get_engine()) == __version__


def test_problem_page_sends_security_headers(isolated_data_dir):
    from fastapi.testclient import TestClient

    from arcadarr.main import create_app

    _make_newer(isolated_data_dir)
    with TestClient(create_app()) as c:
        res = c.get("/")
    assert res.headers["x-frame-options"] == "DENY"
    csp = res.headers["content-security-policy"]
    assert csp.startswith("default-src 'none'; style-src 'sha256-")
    # Exactly the page's one style block is allowed, by its hash; nothing inline else.
    import base64
    import hashlib
    import re

    style = re.search(r"<style>(.*?)</style>", res.text, re.S).group(1)
    digest = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
    assert f"style-src 'sha256-{digest}'" in csp
    assert "unsafe-inline" not in csp and "script-src" not in csp


@pytest.mark.requires_sqlite
def test_the_log_says_a_backup_was_made_and_which_migrations_ran(v0110):
    """The first thing to look for after an upgrade, on the Logs page."""
    from arcadarr.services import logbuffer

    logbuffer.install(None)
    start = logbuffer.buffer._next_id
    db.init_db()
    lines = [r["message"] for r in logbuffer.buffer._records if r["id"] >= start]
    assert any(m.startswith("Backed up the database before upgrading it: ") for m in lines), lines
    for number, name, _ in migrations.MIGRATIONS:
        assert f"Database migration {number} done: {name}" in lines
    db.reset_engine()
    start = logbuffer.buffer._next_id
    db.init_db()  # a restart: nothing to do, and it says so
    lines = [r["message"] for r in logbuffer.buffer._records if r["id"] >= start]
    assert f"Database is up to date (migration {migrations.latest_version()})" in lines
