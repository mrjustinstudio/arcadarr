"""The database is never held while Arcadarr waits on something else, and a
moment when it is busy is a wait or a 503, never a 500.

SQLite has one writer at a time. The grab sweep used to keep a write open
while Prowlarr answered, so on a slow or unreachable Prowlarr every other
write in the app waited out SQLite's 5 s and failed with "database is locked":
the five 500s Schemathesis found on Dec 30 (deleting an API key, linking a
TV, a companion upload, ...).
"""

from __future__ import annotations

import sqlite3
import threading

# Each test runs on Postgres too: there a write waits for a lock another
# transaction holds (lock_timeout, the same LOCK_WAIT_SECONDS), and "held"
# means another connection has a write transaction open.


def _postgres() -> bool:
    from arcadarr.services.backup import external_database

    return external_database()


def _other_engine():
    from sqlalchemy import create_engine

    from arcadarr import db
    from arcadarr.config import settings

    return create_engine(settings.database_url, **db.ENGINE_ARGS)


def _try_write() -> bool:
    """Whether another connection could start a write right now."""
    from arcadarr.config import settings

    if _postgres():
        from sqlalchemy import text

        eng = _other_engine()
        try:
            with eng.connect() as c:
                open_writes = c.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                        "AND pid <> pg_backend_pid() AND backend_xid IS NOT NULL"
                    )
                )
        finally:
            eng.dispose()
        return open_writes == 0
    con = sqlite3.connect(str(settings.db_path), timeout=0)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.rollback()
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        con.close()


def _hold():
    """Hold the database (SQLite) or the api_key table (Postgres) from another
    connection; returns the function that lets go."""
    from arcadarr.config import settings

    if _postgres():
        from sqlalchemy import text

        eng = _other_engine()
        con = eng.connect()
        con.begin()
        # EXCLUSIVE: writes wait, reads (the sign-in check) go on.
        con.execute(text("LOCK TABLE api_key IN EXCLUSIVE MODE"))

        def release():
            con.rollback()
            con.close()
            eng.dispose()

        return release
    hold = sqlite3.connect(str(settings.db_path), check_same_thread=False)
    hold.execute("BEGIN IMMEDIATE")

    def release():
        hold.rollback()
        hold.close()

    return release


def test_a_held_database_answers_503_not_500(client, monkeypatch):
    from arcadarr import db

    monkeypatch.setattr(db, "LOCK_WAIT_SECONDS", 0.2)
    db.reset_engine()
    release = _hold()
    try:
        r = client.post("/api/security/api-keys", json={"name": "busy"})
    finally:
        release()
    assert r.status_code == 503
    assert r.headers["retry-after"] == "5"
    assert "busy" in r.json()["detail"]


def test_a_short_hold_is_waited_out(client):
    release = _hold()
    timer = threading.Timer(1.0, release)
    timer.start()
    try:
        r = client.post("/api/security/api-keys", json={"name": "after a wait"})
    finally:
        timer.join()
    assert r.status_code < 300


def test_nothing_is_held_while_prowlarr_answers(client, monkeypatch):
    from arcadarr import runtime_config
    from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer
    from arcadarr.services import grab_sweep

    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")
    for title in ("Mario", "Zelda", "Metroid"):
        client.post("/api/games", json={"title": title, "platform_slug": "snes"})

    free_during_search = []

    def slow_search(self, path, params=None):
        free_during_search.append(_try_write())
        return []

    monkeypatch.setattr(ProwlarrIndexer, "_get", slow_search)
    grab_sweep.run_grab_sweep(pacing_seconds=0)
    assert free_during_search and all(free_during_search), free_during_search


def test_the_scan_never_keeps_its_write_open_between_files(client, monkeypatch, tmp_path):
    from arcadarr.services import library_scan

    folder = tmp_path / "library" / "snes"
    folder.mkdir(parents=True)
    for i in range(4):
        (folder / f"Game {i} (USA).sfc").write_bytes(bytes([i]) * 2048)
    monkeypatch.setattr(library_scan, "COMMIT_SECONDS", 0.0)

    free_before_each = []
    real = library_scan._record

    def watched(s, fp, *a, **kw):
        free_before_each.append(_try_write())
        return real(s, fp, *a, **kw)

    monkeypatch.setattr(library_scan, "_record", watched)
    library_scan.run(tmp_path / "library", systems=None, monitor=False, hash_max_bytes=1 << 20)
    assert len(free_before_each) == 4 and all(free_before_each), free_before_each
