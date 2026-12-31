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
