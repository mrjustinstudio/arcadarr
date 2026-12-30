"""Five languages (APP-BASELINE.md, item 6): each person's language is kept
on their account, and the server answers in the language the page asks
for. The translation files' own checks are in test_words.py."""

from __future__ import annotations

import sqlite3

from arcadarr import words


def _sign_in_admin(client):
    from arcadarr import security

    security.set_password("correctpassword")
    security.set_auth_required(True)
    assert client.post("/api/security/login", json={"password": "correctpassword"}).status_code == 200


def test_the_language_is_kept_on_the_account(client):
    _sign_in_admin(client)
    assert client.get("/api/security/status").json()["user"]["language"] is None
    r = client.put("/api/users/me/language", json={"language": "fr"})
    assert r.json() == {"language": "fr", "saved": True}
    assert client.get("/api/security/status").json()["user"]["language"] == "fr"
    assert client.put("/api/users/me/language", json={"language": ""}).json()["language"] is None


def test_only_the_five_languages(client):
    r = client.put("/api/users/me/language", json={"language": "xx"})
    assert r.status_code == 422


def test_without_an_account_the_page_keeps_it(client):
    assert client.put("/api/users/me/language", json={"language": "de"}).json() == {
        "language": "de",
        "saved": False,
    }


def test_migration_5_adds_the_column(tmp_path):
    from sqlalchemy import create_engine

    from arcadarr import migrations

    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(64))")
    con.commit()
    con.close()
    with create_engine(f"sqlite:///{db}").begin() as conn:
        migrations._user_language(conn)
        migrations._user_language(conn)  # twice is fine
    cols = [r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(users)")]
    assert "language" in cols


def test_the_header_picks_the_language():
    assert words.from_header("es-MX,es;q=0.9,en;q=0.8") == "es-MX"
    assert words.from_header("") is None
    assert words.from_header("<script>") is None
    assert words.file_for("es-MX") == "es"
    assert words.file_for("pt-PT") == "pt-BR"
    assert words.file_for("en-GB") is None
