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
        "game": [{"name": "id", "type": Integer()}, {"name": "title", "type": String(255)}],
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
    # A text column holds any length; last_status and title are cut to fit
    # on the way in (models.Clipped). A 64-bit column takes the id:
    live["game"][0]["type"] = BigInteger()
    assert cli._values_that_dont_fit(target, [Game.__table__], rows) == []
