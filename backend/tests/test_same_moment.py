"""Two writes of the same new row at the same moment don't clash (ZAP, Dec 31:
Save clicked twice gave "UNIQUE constraint failed: setting.key", a 500)."""

from __future__ import annotations

import threading
import warnings


def _at_once(fn, n=2):
    """Run ``fn(i)`` in ``n`` threads released together; return their errors."""
    start = threading.Barrier(n)
    errors: list[BaseException] = []

    def run(i):
        start.wait()
        try:
            fn(i)
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    return errors


def test_two_saves_of_the_same_new_key_at_once():
    from arcadarr import runtime_config

    for round_ in range(15):
        key = f"test.same_moment.{round_}"
        assert _at_once(lambda i, key=key: runtime_config.set_value(key, f"v{i}")) == []
        assert runtime_config.get_with_fallback(key, None) in ("v0", "v1")


def test_two_clears_of_the_same_key_at_once_warn_about_nothing():
    from arcadarr import runtime_config

    for round_ in range(10):
        key = f"test.clear.{round_}"
        runtime_config.set_value(key, "x")
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert _at_once(lambda i, key=key: runtime_config.delete(key)) == []
        assert runtime_config.get_with_fallback(key, None) is None


def test_two_settings_forms_saved_at_once(client):
    values = {"loops.queue_watcher.enabled": "true", "schedules.queue_watcher": "60"}
    results = []

    def put(i):
        results.append(client.put("/api/settings", json={"values": values}).status_code)

    assert _at_once(put) == []
    assert results == [200, 200]
    got = client.get("/api/settings").json()["values"]
    assert got["schedules.queue_watcher"] == "60"


def test_a_form_that_fails_halfway_saves_nothing(client, monkeypatch):
    from fastapi.testclient import TestClient

    from arcadarr import runtime_config
    from arcadarr.main import create_app

    runtime_config.set_value("schedules.grab_sweep", "3600")
    real = runtime_config.write

    def write_then_fail(session, values):
        real(session, values)  # every key written ...
        raise RuntimeError("the disk went away")  # ... and the commit never comes

    monkeypatch.setattr(runtime_config, "write", write_then_fail)
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        r = c.put(
            "/api/settings",
            json={"values": {"schedules.queue_watcher": "60", "schedules.grab_sweep": ""}},
        )
    assert r.status_code == 500
    monkeypatch.setattr(runtime_config, "write", real)
    assert runtime_config.get_with_fallback("schedules.queue_watcher", None) is None
    assert runtime_config.get_with_fallback("schedules.grab_sweep", None) == "3600"


def test_searches_at_once_keep_every_count():
    from arcadarr.db import SessionLocal
    from arcadarr.models import IndexerHealth
    from arcadarr.services import indexer_registry

    def search(i):
        indexer_registry._record_health("Prowlarr", ok=i % 2 == 0, latency_ms=10, status="ok")

    assert _at_once(search, n=6) == []
    with SessionLocal() as s:
        row = s.get(IndexerHealth, "Prowlarr")
        assert (row.success_count, row.fail_count, row.total_latency_ms) == (3, 3, 60)


def test_a_discovery_seen_twice_is_one_row_that_keeps_dismissed():
    from types import SimpleNamespace

    from sqlalchemy import func, select

    from arcadarr.db import SessionLocal
    from arcadarr.models import DiscoveredCandidate
    from arcadarr.services import discovery

    c = SimpleNamespace(
        provider="igdb", provider_id=7, title="Old", cover_url=None, description=None, release_date=None
    )
    with SessionLocal() as s:
        discovery._upsert_discovery(s, c, "snes")
        s.commit()
        row = s.scalar(select(DiscoveredCandidate))
        row.dismissed = True
        s.commit()
    c.title = "New"
    assert _at_once(lambda i: _upsert_in_own_session(discovery, c)) == []
    with SessionLocal() as s:
        assert s.scalar(select(func.count(DiscoveredCandidate.id))) == 1
        row = s.scalar(select(DiscoveredCandidate))
        assert (row.title, row.dismissed) == ("New", True)


def _upsert_in_own_session(discovery, c):
    from arcadarr.db import SessionLocal

    with SessionLocal() as s:
        discovery._upsert_discovery(s, c, "snes")
        s.commit()


def test_folder_one_is_there_from_the_start_and_reading_never_makes_it():
    from sqlalchemy import delete

    from arcadarr.db import SessionLocal, get_engine, init_db
    from arcadarr.models import LibraryFolder
    from arcadarr.services import library_folders

    with SessionLocal() as s:
        assert s.get(LibraryFolder, 1) is not None
        s.execute(delete(LibraryFolder))
        s.commit()
    # A read finds it gone and makes it in its own transaction: the reader's
    # own session is left with nothing to save.
    with SessionLocal() as s:
        assert [f.id for f in library_folders.all_folders(s)] == [1]
        assert not s.new and not s.dirty
    with SessionLocal() as s:
        s.execute(delete(LibraryFolder))
        s.commit()
    init_db()
    with SessionLocal() as s:
        assert s.get(LibraryFolder, 1) is not None
    # Two at once don't clash.
    with SessionLocal() as s:
        s.execute(delete(LibraryFolder))
        s.commit()
    assert _at_once(lambda i: library_folders.make_main(get_engine())) == []


def test_a_clash_no_route_handles_is_a_409_in_words_and_logged(client, monkeypatch, caplog):
    from fastapi.testclient import TestClient
    from sqlalchemy.exc import IntegrityError

    from arcadarr.api import settings as settings_api
    from arcadarr.main import create_app

    def clash(*a, **k):
        raise IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed: setting.key"))

    monkeypatch.setattr(settings_api.runtime_config, "write", clash)
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        r = c.put("/api/settings", json={"values": {"schedules.queue_watcher": "60"}})
    assert r.status_code == 409
    assert r.json()["detail"] == "This was changed at the same moment. Try again."
    assert any(rec.levelname == "ERROR" and "clashed" in rec.getMessage() for rec in caplog.records)


def test_saving_folder_one_moves_the_id_counter_past_it(client, tmp_path_factory):
    """A folder added after folder 1 gets id 2, not 1 again (Postgres's own
    counter doesn't move for a row given its id)."""
    d = tmp_path_factory.mktemp("second-folder")
    (d / "x.sfc").write_bytes(b"x")
    r = client.post("/api/library-folders", json={"name": "Two", "path": str(d)})
    assert r.status_code == 201, r.text
    assert r.json()["id"] == 2
