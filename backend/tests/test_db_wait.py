"""When Postgres makes a request wait too long, or lets go of it, the answer is
the same "busy, try again" 503 SQLite gives for a locked file: not a 500, and
not a page that never loads. The driver's errors are faked here; the
Postgres job runs the real thing."""

from __future__ import annotations

import pytest
from sqlalchemy import exc as sa_exc


class _PgError(Exception):
    """Looks like a psycopg error: it carries a sqlstate."""

    def __init__(self, sqlstate: str, text: str = "an error"):
        super().__init__(text)
        self.sqlstate = sqlstate


def _wrapped(sqlstate=None, *, invalidated=False, text="an error"):
    orig = _PgError(sqlstate, text) if sqlstate else Exception(text)
    return sa_exc.OperationalError("SELECT 1", {}, orig, connection_invalidated=invalidated)


@pytest.mark.parametrize(
    "sqlstate",
    ["55P03", "40P01", "40001", "57014", "25P03", "57P01", "08006", "08001"],
)
def test_postgres_waits_and_lost_connections_are_busy(sqlstate):
    from arcadarr.db import is_busy

    assert is_busy(_wrapped(sqlstate))


def test_other_database_errors_are_not_busy():
    from arcadarr.db import is_busy

    assert not is_busy(_wrapped("42P01", text='relation "setting" does not exist'))
    assert not is_busy(_wrapped(text="disk I/O error"))
    assert not is_busy(ValueError("not a database error"))


def test_a_lost_connection_and_a_full_pool_are_busy():
    from arcadarr.db import is_busy

    assert is_busy(_wrapped(invalidated=True))
    assert is_busy(sa_exc.TimeoutError("QueuePool limit reached"))
    assert is_busy(_wrapped(text="database is locked"))


@pytest.mark.parametrize(
    "error",
    [
        _wrapped("55P03", text="canceling statement due to lock timeout"),
        _wrapped("40P01", text="deadlock detected"),
        _wrapped(invalidated=True, text="server closed the connection unexpectedly"),
        sa_exc.TimeoutError("QueuePool limit of size 10 overflow 40 reached"),
    ],
    ids=["lock timeout", "deadlock", "lost connection", "pool full"],
)
def test_each_answers_503_with_retry_after(client, monkeypatch, error):
    from fastapi.testclient import TestClient

    from arcadarr.api import settings as settings_api
    from arcadarr.main import create_app

    def wait_too_long(*a, **k):
        raise error

    monkeypatch.setattr(settings_api.runtime_config, "write", wait_too_long)
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        r = c.put("/api/settings", json={"values": {"schedules.queue_watcher": "60"}})
    assert r.status_code == 503
    assert r.headers["Retry-After"] == "5"
    assert "Try again" in r.json()["detail"]


def test_any_other_database_error_is_still_a_500(client, monkeypatch):
    from fastapi.testclient import TestClient

    from arcadarr.api import settings as settings_api
    from arcadarr.main import create_app

    def broken(*a, **k):
        raise sa_exc.ProgrammingError("SELECT", {}, _PgError("42P01", "relation does not exist"))

    monkeypatch.setattr(settings_api.runtime_config, "write", broken)
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        r = c.put("/api/settings", json={"values": {"schedules.queue_watcher": "60"}})
    assert r.status_code == 500


def test_postgres_gets_a_lock_time_limit_and_keeps_pgoptions(monkeypatch):
    from arcadarr import db

    monkeypatch.delenv("PGOPTIONS", raising=False)
    assert db._postgres_args("postgresql+psycopg://a@h/d") == {"options": "-c lock_timeout=10000"}
    monkeypatch.setenv("PGOPTIONS", "-c idle_in_transaction_session_timeout=60000")
    assert db._postgres_args("postgresql+psycopg://a@h/d") == {
        "options": "-c lock_timeout=10000 -c idle_in_transaction_session_timeout=60000"
    }
    assert db._postgres_args("mysql://a@h/d") == {}


@pytest.mark.parametrize(
    ("orig", "status", "words"),
    [
        (_PgError("22003", "integer out of range"), 422, "A number is too big."),
        (Exception("PostgreSQL text fields cannot contain NUL (0x00) bytes"), 400, "NUL"),
        (_PgError("22001", "value too long for type character varying(64)"), 422, "too long"),
    ],
    ids=["number out of range", "NUL", "too long"],
)
def test_values_postgres_refuses_are_answered_in_words(client, monkeypatch, orig, status, words):
    from fastapi.testclient import TestClient

    from arcadarr.api import settings as settings_api
    from arcadarr.main import create_app

    def refused(*a, **k):
        raise sa_exc.DataError("INSERT", {}, orig)

    monkeypatch.setattr(settings_api.runtime_config, "write", refused)
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        r = c.put("/api/settings", json={"values": {"schedules.queue_watcher": "60"}})
    assert r.status_code == status
    assert words in r.json()["detail"]


def test_any_other_refused_value_is_still_a_500(client, monkeypatch):
    from fastapi.testclient import TestClient

    from arcadarr.api import settings as settings_api
    from arcadarr.main import create_app

    def refused(*a, **k):
        raise sa_exc.DataError("INSERT", {}, _PgError("22P02", "invalid input syntax"))

    monkeypatch.setattr(settings_api.runtime_config, "write", refused)
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        assert c.put("/api/settings", json={"values": {"schedules.queue_watcher": "60"}}).status_code == 500


def test_whole_numbers_are_64_bits_on_postgres_and_unchanged_on_sqlite():
    from sqlalchemy.dialects import postgresql, sqlite
    from sqlalchemy.schema import CreateTable

    from arcadarr.models import Game

    pg = str(CreateTable(Game.__table__).compile(dialect=postgresql.dialect()))
    assert "id BIGSERIAL" in pg and "platform_id BIGINT" in pg
    lite = str(CreateTable(Game.__table__).compile(dialect=sqlite.dialect()))
    assert "id INTEGER NOT NULL" in lite and "BIGINT" not in lite.split("platform_id", 1)[1].split(",", 1)[0]


def test_outside_text_is_cut_to_fit_on_postgres_only():
    from sqlalchemy.dialects import postgresql, sqlite

    from arcadarr.models import Grab

    col = Grab.__table__.c.indexer_name.type
    long = "r" * 2000
    assert col.process_bind_param(long, postgresql.dialect()) == "r" * 128
    assert col.process_bind_param(long, sqlite.dialect()) == long
    assert col.process_bind_param(None, postgresql.dialect()) is None


def test_names_that_are_compared_are_never_cut():
    """A blocked release is known by its whole name as the indexer sends it,
    and discovery compares titles: a cut one would never match again."""
    from sqlalchemy import Text

    from arcadarr.models import BlocklistEntry, DiscoveredCandidate, Game, Grab

    compared = (Game.title, Grab.release_title, BlocklistEntry.release_title, DiscoveredCandidate.title)
    for col in (c.property.columns[0] for c in compared):
        assert type(col.type) is Text, col
