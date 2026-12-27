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
