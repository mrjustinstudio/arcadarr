"""A database error never carries the values being written into the log: a
failed save of a secret setting leaves the secret out of the log file and the
Logs page. SQLAlchemy adds "[parameters: ...]" to its errors unless the
engine says hide_parameters, and redact() can't spot a bare value."""

from __future__ import annotations

import pytest

MADE_UP = "MADEUPVALUE123"


@pytest.fixture
def real_logs(tmp_path):
    from arcadarr.services import logbuffer

    logbuffer.uninstall()
    logbuffer.install(tmp_path)
    yield tmp_path / "logs"
    logbuffer.uninstall()


def test_every_engine_hides_the_values(tmp_path):
    from arcadarr import db

    assert db.ENGINE_ARGS["hide_parameters"] is True
    assert db.get_engine().hide_parameters is True


def test_a_failed_secret_save_leaves_the_value_out_of_the_log(real_logs, client, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import insert

    from arcadarr import runtime_config
    from arcadarr.api import settings as settings_api
    from arcadarr.main import create_app
    from arcadarr.models import Setting

    runtime_config.set_value("metadata.igdb.client_secret", "the-old-one")

    def plain_insert(session, values):
        # A real failing write with the secret as a bound value: the key is
        # already there, so the database refuses it (UNIQUE).
        session.execute(insert(Setting).values(key="metadata.igdb.client_secret", value=MADE_UP))

    monkeypatch.setattr(settings_api.runtime_config, "write", plain_insert)
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        r = c.put("/api/settings", json={"values": {"metadata.igdb.client_secret": MADE_UP}})
        assert r.status_code == 409
        page = c.get("/api/system/logs", params={"level": "error"}).json()
        log_file = c.get("/api/system/logs/files/arcadarr.log").text

    assert "clashed" in str(page)  # the error was logged ...
    assert MADE_UP not in str(page)  # ... without the value
    assert "UNIQUE" in log_file or "unique" in log_file.lower()
    assert MADE_UP not in log_file
    assert MADE_UP not in (real_logs / "arcadarr.log").read_text(encoding="utf-8")
    assert MADE_UP not in r.text


def test_a_database_error_text_leaves_the_values_out():
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from arcadarr.db import get_engine

    with get_engine().connect() as conn:
        with pytest.raises(DBAPIError) as caught:
            conn.execute(text("INSERT INTO no_such_table (v) VALUES (:v)"), {"v": MADE_UP})
    assert MADE_UP not in str(caught.value)
    assert "hidden" in str(caught.value)


# Postgres's own error text: SQLAlchemy's wrapping of a psycopg NOT NULL
# failure, as it appears in a message and in a traceback.
PG_ERROR = (
    '(psycopg.errors.NotNullViolation) null value in column "key" of relation "setting" '
    "violates not-null constraint\n"
    f"DETAIL:  Failing row contains (null, {MADE_UP}, 2026-12-30 19:00:00).\n"
    "[SQL: INSERT INTO setting (key, value, updated_at) VALUES (%(key)s, %(value)s, %(updated_at)s)]\n"
    "[SQL parameters hidden due to hide_parameters=True]\n"
    "(Background on this error at: https://sqlalche.me/e/20/gkpj)"
)


def test_redact_leaves_out_a_postgres_detail_and_keeps_the_rest():
    from arcadarr.services.logbuffer import redact

    out = redact(PG_ERROR)
    assert MADE_UP not in out
    assert "violates not-null constraint" in out
    assert "DETAIL: (left out" in out
    assert "[SQL: INSERT INTO setting" in out and "Background on this error" in out
    # A unique clash, at the end of the text, and a detail over two lines.
    assert MADE_UP not in redact(f"duplicate key\nDETAIL:  Key (key)=({MADE_UP}) already exists.")
    assert MADE_UP not in redact(f"x\nDETAIL:  Failing row contains (a\n{MADE_UP}).\nHINT:  y")
    assert redact("no detail here") == "no detail here"


def test_safe_error_words_use_postgres_summary_only():
    from types import SimpleNamespace

    from sqlalchemy.exc import IntegrityError

    from arcadarr.db import error_words

    orig = Exception(PG_ERROR)
    orig.diag = SimpleNamespace(
        message_primary='null value in column "key" violates not-null constraint',
        constraint_name=None,
    )
    assert error_words(IntegrityError("INSERT", {}, orig)) == (
        'null value in column "key" violates not-null constraint'
    )
    orig.diag.constraint_name = "setting_pkey"
    assert error_words(IntegrityError("INSERT", {}, orig)).endswith("(setting_pkey)")
    assert error_words(
        IntegrityError("INSERT", {}, Exception("NOT NULL constraint failed: setting.key"))
    ) == ("NOT NULL constraint failed: setting.key")


def test_a_loop_message_is_redacted_like_the_log():
    from arcadarr.services import loop_status

    run = loop_status.record_run("test_loop", ok=False, message=PG_ERROR)
    assert MADE_UP not in run.message


def test_a_not_null_failure_holding_a_secret_stays_out_of_the_log(real_logs, client, monkeypatch):
    """Real on the Postgres job, where the error carries "Failing row contains
    (...)" with the secret in it; on SQLite the error never had the row."""
    from fastapi.testclient import TestClient
    from sqlalchemy import insert

    from arcadarr.api import settings as settings_api
    from arcadarr.main import create_app
    from arcadarr.models import Setting

    def null_key(session, values):
        session.execute(insert(Setting).values(key=None, value=MADE_UP))

    monkeypatch.setattr(settings_api.runtime_config, "write", null_key)
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        r = c.put("/api/settings", json={"values": {"metadata.igdb.client_secret": MADE_UP}})
        assert r.status_code == 409
        page = c.get("/api/system/logs", params={"level": "error"}).json()
        log_file = c.get("/api/system/logs/files/arcadarr.log").text
    assert "clashed" in str(page)
    assert MADE_UP not in str(page)
    assert MADE_UP not in log_file
    assert MADE_UP not in (real_logs / "arcadarr.log").read_text(encoding="utf-8")


class _FakePgError(Exception):
    """Stands in for psycopg's error: its text carries Postgres's DETAIL."""


def _save_with_a_failing_row():
    # Called in place of the real write, so the traceback has a frame from
    # this file, the way a real failure has one from runtime_config.py.
    from sqlalchemy.exc import IntegrityError

    try:
        raise _FakePgError(
            'null value in column "key" violates not-null constraint\n'
            f"DETAIL:  Failing row contains (null, {MADE_UP})."
        )
    except _FakePgError as e:
        raise IntegrityError("INSERT INTO setting ...", {}, e) from e


def test_a_chained_traceback_loses_both_details_and_keeps_our_own_line():
    import logging
    import traceback

    from arcadarr.services.logbuffer import redact

    try:
        _save_with_a_failing_row()
    except Exception as e:
        text = "".join(traceback.format_exception(e))
        logged = logging.Formatter().formatException((type(e), e, e.__traceback__))
    assert text.count("DETAIL:") == 2  # the driver's error and SQLAlchemy's
    assert "The above exception was the direct cause" in text
    for out in (redact(text), redact(logged)):
        assert MADE_UP not in out
        assert "The above exception was the direct cause" in out
        assert "in _save_with_a_failing_row" in out  # our own file and line, kept
        assert out.count("test_db_errors_hide_values.py") >= 2
