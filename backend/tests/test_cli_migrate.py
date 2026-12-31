"""arcadarr migrate-db — copy current DB into a target URL.

We migrate to a fresh SQLite-in-memory URL so the test runs
self-contained on either CI engine. Postgres-specific behaviour
(sequence reset) isn't exercised here; the SQLite path through the
function covers the row-copy logic that matters for correctness.
"""

from __future__ import annotations

import pytest

from arcadarr import cli


def _run(capsys, argv):
    rc = cli.dispatch(argv)
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_migrate_db_requires_to(client, capsys):
    # argparse rejects missing --to before our handler runs and
    # exits the process with status 2.
    with pytest.raises(SystemExit) as exc:
        cli.dispatch(["migrate-db"])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert "--to" in captured.err


def test_migrate_db_to_self_is_noop(client, capsys, isolated_data_dir):
    """Pointing --to at the current URL aborts cleanly without touching anything."""
    from arcadarr import db as db_module

    current_url = str(db_module.get_engine().url)
    rc, out, _ = _run(capsys, ["migrate-db", "--to", current_url, "--yes"])
    assert rc == 0
    assert "Nothing to do" in out


def test_migrate_db_copies_rows_to_target(client, capsys, tmp_path, sample_game):
    """Copy current SQLite DB into a fresh file:// SQLite target and
    confirm rows show up."""
    from sqlalchemy import create_engine, select

    from arcadarr.models import Game

    target_path = tmp_path / "target.db"
    target_url = f"sqlite:///{target_path}"

    rc, out, _ = _run(capsys, ["migrate-db", "--to", target_url, "--yes"])
    assert rc == 0, out
    assert "Migrated" in out
    assert "game: 1 rows" in out  # one game from sample_game

    # Confirm by querying the target directly.
    target_engine = create_engine(target_url, future=True)
    from sqlalchemy.orm import Session as _Session

    with _Session(target_engine) as s:
        rows = s.scalars(select(Game)).all()
        assert len(rows) == 1
        assert rows[0].title == sample_game.title


def test_migrate_db_copies_the_migrations_done_and_checks_the_counts(client, capsys, tmp_path, sample_game):
    """Without the migrations' own table the first start on the target ran
    every migration again over the copied rows."""
    from sqlalchemy import create_engine

    from arcadarr import migrations

    target_url = f"sqlite:///{tmp_path / 'target.db'}"
    rc, out, err = _run(capsys, ["migrate-db", "--to", target_url, "--yes"])
    assert rc == 0, err
    assert migrations.current_version(create_engine(target_url)) == migrations.latest_version()
    assert "don't match" not in err


def test_migrate_db_never_prints_the_targets_password(client, capsys):
    rc, out, err = _run(
        capsys, ["migrate-db", "--to", "postgresql+psycopg://arcadarr:MADEUPPASSWORD@127.0.0.1:1/x", "--yes"]
    )
    assert rc == 1
    assert "MADEUPPASSWORD" not in out + err
    assert "***" in out


def test_values_postgres_would_refuse_stop_the_move_first(monkeypatch):
    """SQLite keeps text of any length, a NUL and any whole number; the
    target's own columns decide, and nothing is copied while one doesn't fit."""
    from types import SimpleNamespace

    import sqlalchemy
    from sqlalchemy import BigInteger, Integer, String, Text

    from arcadarr.models import DatSource, Game

    live = {
        "dat_source": [
            {"name": "id", "type": Integer()},
            {"name": "name", "type": String(64)},
            {"name": "url", "type": Text()},
            {"name": "last_status", "type": String(64)},
        ],
        "game": [{"name": "id", "type": Integer()}, {"name": "title", "type": Text()}],
    }
    monkeypatch.setattr(sqlalchemy, "inspect", lambda e: SimpleNamespace(get_columns=lambda t: live[t]))
    target = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
    rows = {
        "dat_source": [
            {"id": 1, "name": "a" * 300, "url": "u" * 5000, "last_status": "s" * 900},
            {"id": 2, "name": "fine", "url": "x\x00y"},
        ],
        "game": [{"id": 2**31, "title": "t" * 900}],
    }
    out = cli._values_that_dont_fit(target, [DatSource.__table__, Game.__table__], rows)
    assert out == [
        "dat_source.name (row 1): 300 characters; the column holds 64",
        "dat_source.url (row 2): has a NUL character, which Postgres can't hold",
        f"game.id (row {2**31}): {2**31} is past what the column holds",
    ]
    # A text column holds any length; last_status is cut to fit
    # on the way in (models.Clipped). A 64-bit column takes the id:
    live["game"][0]["type"] = BigInteger()
    assert cli._values_that_dont_fit(target, [Game.__table__], rows) == []


@pytest.fixture
def foreign_keys_on(monkeypatch):
    """migrate-db's own target engine checks foreign keys, as Postgres
    always does (SQLite only when asked)."""
    import sqlalchemy
    from sqlalchemy import event

    real = sqlalchemy.create_engine

    def with_foreign_keys(url, **kw):
        eng = real(url, **kw)
        if str(url).startswith("sqlite"):
            event.listen(eng, "connect", lambda c, r: c.execute("PRAGMA foreign_keys=ON"))
        return eng

    monkeypatch.setattr(sqlalchemy, "create_engine", with_foreign_keys)
    return real


def _count(real, url, table):
    from sqlalchemy import func, select

    with real(url).connect() as c:
        return c.scalar(select(func.count()).select_from(table))


def test_an_empty_target_takes_the_copy_with_only_yes(client, capsys, tmp_path, sample_game, foreign_keys_on):
    from arcadarr.models import Game

    url = f"sqlite:///{tmp_path / 'empty.db'}"
    rc, out, err = _run(capsys, ["migrate-db", "--to", url, "--yes"])
    assert rc == 0, err
    assert url not in out.split("Next steps:")[1]  # the address holds the password
    assert _count(foreign_keys_on, url, Game.__table__) == 1


def test_a_full_target_is_refused_and_left_as_it_was(client, capsys, tmp_path, sample_game, foreign_keys_on):
    """A second run weeks after the move must not wipe the live database:
    --yes alone refuses, names what's there, and changes nothing."""
    from arcadarr.models import Game

    url = f"sqlite:///{tmp_path / 'live.db'}"
    assert _run(capsys, ["migrate-db", "--to", url, "--yes"])[0] == 0
    with foreign_keys_on(url).begin() as c:
        c.execute(Game.__table__.update().values(title="Changed on the target"))
    rc, out, err = _run(capsys, ["migrate-db", "--to", url, "--yes"])
    assert rc == 1
    assert "1 game rows" in err and "Nothing was changed" in err and "--replace" in err
    with foreign_keys_on(url).connect() as c:
        from sqlalchemy import select

        assert c.scalar(select(Game.__table__.c.title)) == "Changed on the target"


def test_replace_empties_the_target_and_copies_twice_over(
    client, capsys, tmp_path, sample_game, foreign_keys_on
):
    from arcadarr.models import Game

    url = f"sqlite:///{tmp_path / 'again.db'}"
    for _ in range(3):  # the first fills it, then --replace twice
        rc, out, err = _run(capsys, ["migrate-db", "--to", url, "--yes", "--replace"])
        assert rc == 0, err
    assert _count(foreign_keys_on, url, Game.__table__) == 1


def test_the_question_says_the_target_will_be_emptied(client, capsys, tmp_path, sample_game, monkeypatch):
    url = f"sqlite:///{tmp_path / 'ask.db'}"
    assert _run(capsys, ["migrate-db", "--to", url, "--yes"])[0] == 0
    asked = []
    monkeypatch.setattr("builtins.input", lambda q: asked.append(q) or "n")
    rc, out, err = _run(capsys, ["migrate-db", "--to", url, "--replace"])
    assert rc == 0 and "Nothing was changed" in out
    assert "Empty the target (1 game rows" in asked[0]


def test_another_apps_database_is_refused_even_with_replace(client, capsys, tmp_path, sample_game):
    """Tables with our names but no migrations table of ours: something else's,
    and never emptied. An SQLite file that exists counts the same."""
    import sqlite3

    path = tmp_path / "other-app.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE game (id INTEGER PRIMARY KEY, name TEXT)")
    con.execute("INSERT INTO game (name) VALUES ('theirs')")
    con.commit()
    con.close()
    rc, out, err = _run(capsys, ["migrate-db", "--to", f"sqlite:///{path}", "--yes", "--replace"])
    assert rc == 1
    assert "isn't an Arcadarr database: game" in err and "Nothing was changed" in err
    con = sqlite3.connect(path)
    assert con.execute("SELECT name FROM game").fetchall() == [("theirs",)]
    assert [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")] == ["game"]
    con.close()


def test_a_first_run_that_stopped_after_making_the_tables_can_go_on(
    client, capsys, tmp_path, sample_game, foreign_keys_on
):
    """create_all finished but the migrations table didn't: our tables, empty,
    and no migrations table. Not locked out."""
    from arcadarr.models import Base, Game

    url = f"sqlite:///{tmp_path / 'half.db'}"
    Base.metadata.create_all(foreign_keys_on(url))
    rc, out, err = _run(capsys, ["migrate-db", "--to", url, "--yes"])
    assert rc == 0, err
    assert _count(foreign_keys_on, url, Game.__table__) == 1


def _rails_shaped(path, with_rows):
    """A Rails app's database: its own schema_migrations and users."""
    import sqlite3

    con = sqlite3.connect(path)
    con.execute("CREATE TABLE schema_migrations (version varchar PRIMARY KEY)")
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email varchar, encrypted_password varchar)")
    if with_rows:
        con.execute("INSERT INTO schema_migrations VALUES ('20240101000000')")
        con.execute("INSERT INTO users (email) VALUES ('someone@example.com')")
    con.commit()
    con.close()


def _shape(path):
    import sqlite3

    con = sqlite3.connect(path)
    try:
        tables = {
            t: (
                [r[1] for r in con.execute(f"PRAGMA table_info({t})")],
                con.execute(f"SELECT * FROM {t}").fetchall(),
            )
            for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        }
    finally:
        con.close()
    return tables


@pytest.mark.parametrize("with_rows", [True, False], ids=["full", "empty"])
@pytest.mark.parametrize("replace", [False, True], ids=["yes", "replace"])
def test_a_rails_database_is_refused_and_left_as_it_was(
    client, capsys, tmp_path, sample_game, with_rows, replace
):
    """Same names (schema_migrations, users), not ours: refused, never
    altered, even empty and even with --replace."""
    path = tmp_path / "rails.db"
    _rails_shaped(path, with_rows)
    before = _shape(path)
    argv = ["migrate-db", "--to", f"sqlite:///{path}", "--yes"] + (["--replace"] if replace else [])
    rc, out, err = _run(capsys, argv)
    assert rc == 1
    assert "isn't an Arcadarr database: schema_migrations, users" in err
    assert "Nothing was changed" in err
    assert _shape(path) == before


def test_an_older_arcadarr_database_with_fewer_columns_is_still_ours(
    client, capsys, tmp_path, sample_game, foreign_keys_on
):
    """An install from an older version: our migrations table and first
    tables, but a column added since is missing. It's ours: refused for its
    rows without --replace, and replaced with it."""
    from sqlalchemy import text

    from arcadarr.models import Game

    url = f"sqlite:///{tmp_path / 'older.db'}"
    assert _run(capsys, ["migrate-db", "--to", url, "--yes"])[0] == 0
    with foreign_keys_on(url).begin() as c:
        c.execute(text("ALTER TABLE game DROP COLUMN retroachievements_id"))
    rc, out, err = _run(capsys, ["migrate-db", "--to", url, "--yes"])
    assert rc == 1 and "already holds an Arcadarr database" in err
    rc, out, err = _run(capsys, ["migrate-db", "--to", url, "--yes", "--replace"])
    assert rc == 0, err
    assert _count(foreign_keys_on, url, Game.__table__) == 1


def test_our_tables_with_other_columns_and_no_rows_are_not_a_first_run(client, capsys, tmp_path, sample_game):
    """Empty, our names, no migrations table, but not exactly our columns:
    something else's, so create_all and the column adding leave it alone."""
    import sqlite3

    path = tmp_path / "lookalike.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE game (id INTEGER PRIMARY KEY, name TEXT)")
    con.commit()
    con.close()
    before = _shape(path)
    rc, out, err = _run(capsys, ["migrate-db", "--to", f"sqlite:///{path}", "--yes"])
    assert rc == 1 and "isn't an Arcadarr database: game" in err
    assert _shape(path) == before
