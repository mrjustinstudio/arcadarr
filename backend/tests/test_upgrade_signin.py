"""Updating a real 0.11.0 database to 0.11.1: sign-in comes back on.

tests/fixtures/arcadarr-v0.11.0.db was written by 0.11.0 (made-up games).
0.11.0 could save sign-in as off by itself; 0.11.1's first start turns it
back on once.
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from arcadarr import config, db, security

# The 0.11.0 file is SQLite. test_signin_default.py covers the same start on
# PostgreSQL.
pytestmark = pytest.mark.requires_sqlite

FIXTURE = Path(__file__).parent / "fixtures" / "arcadarr-v0.11.0.db"


@pytest.fixture
def from_0110(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    shutil.copy(FIXTURE, data / "arcadarr.db")
    monkeypatch.setattr(config.settings, "data_dir", data)
    monkeypatch.setattr(config.settings, "library_dir", None)
    monkeypatch.setattr(config.settings, "box_art_auto", False)
    db.reset_engine()
    yield data / "arcadarr.db"
    db.reset_engine()


def _store(path: Path, **values: str) -> None:
    """Write settings into the 0.11.0 file as 0.11.0 would have."""
    with sqlite3.connect(path) as c:
        for key, value in values.items():
            c.execute(
                "INSERT OR REPLACE INTO setting (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)",
                (key, value),
            )


def _start():
    from arcadarr.main import create_app

    return TestClient(create_app())


def test_off_with_an_account_asks_for_sign_in(from_0110):
    _store(
        from_0110,
        **{
            security.AUTH_REQUIRED_KEY: "false",
            security.PASSWORD_HASH_KEY: security.hash_password("correct horse"),
        },
    )
    with _start() as c:
        assert c.get("/api/games").status_code == 401
        status = c.get("/api/security/status").json()
        assert status["auth_required"] is True and status["setup_required"] is False
        assert c.post("/api/security/login", json={"password": "correct horse"}).status_code == 200
        assert {g["title"] for g in c.get("/api/games").json()} == {"Fixture Quest", "Wanted Thing"}


def test_off_with_no_account_gets_the_first_run_page(from_0110):
    # As someone from 0.10 or earlier with sign-in off and no password.
    _store(from_0110, **{security.AUTH_REQUIRED_KEY: "false"})
    with _start() as c:
        assert c.get("/api/games").status_code == 401
        assert c.get("/api/security/status").json()["setup_required"] is True


def test_never_set_with_no_account_gets_the_first_run_page(from_0110):
    with _start() as c:
        assert c.get("/api/games").status_code == 401
        assert c.get("/api/security/status").json()["setup_required"] is True


def test_turned_off_again_stays_off(from_0110):
    _store(
        from_0110,
        **{
            security.AUTH_REQUIRED_KEY: "false",
            security.PASSWORD_HASH_KEY: security.hash_password("correct horse"),
        },
    )
    with _start():
        pass
    security.set_auth_required(False)
    with _start() as c:
        assert c.get("/api/games").status_code == 200
