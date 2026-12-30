"""Numbered schema migrations and the database's schema version.

``db.init_db`` first does what it always has, on every start: create
missing tables, add missing nullable columns and missing indexes. Those
are safe to repeat, so adding a nullable column still needs nothing here.

Anything else (a rename, a NOT NULL column with a backfill, a type change,
moving data) is a numbered migration in ``MIGRATIONS``. Each runs once, in
order, in its own transaction, and is recorded in ``schema_migrations``
(version, name, applied_at). The highest recorded number is the schema
version, shown on System > Status.

To add one: append ``(next number, "short name", function)``; the function
gets a SQLAlchemy ``Connection`` inside the transaction. Never renumber or
remove one that has shipped. ``tests/test_migrations.py`` upgrades a
database made by v0.11.0 to the current schema.

A database whose schema version is higher than this code knows (made by a
newer Arcadarr) is refused rather than run against, since this code could
damage it.

Before an upgrade (pending migrations, or a different Arcadarr version
than the one that last opened the database) ``db.init_db`` takes a backup
named for both versions, ``arcadarr-<when>-v0.11.0-before-0.12.0.db.gz``.
If that backup can't be made, nothing is changed and the app doesn't start.

The three ways a start can stop here (newer database, no backup, a failed
upgrade) are ``StartupProblem``s: the server still starts, and every page
shows a plain page saying what happened and what to do (main.py).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import (
    Column,
    Connection,
    Engine,
    Integer,
    MetaData,
    String,
    Table,
    func,
    inspect,
    select,
    text,
)

_meta = MetaData()
schema_migrations = Table(
    "schema_migrations",
    _meta,
    Column("version", Integer, primary_key=True, autoincrement=False),
    Column("name", String(200), nullable=False),
    Column("applied_at", String(40), nullable=False),
)


def _columns(conn: Connection, table: str) -> set[str]:
    """The live table's column names, on SQLite and Postgres alike (PRAGMA
    table_info is SQLite's only)."""
    return {c["name"] for c in inspect(conn).get_columns(table)}


def _after_own_id(conn: Connection, table: str) -> None:
    """After an INSERT with its own id: Postgres's id counter doesn't move for
    it, so the next row would get that id again. Move the counter past it.
    (table is one of this file's own table names, never typed.)"""
    if conn.dialect.name == "postgresql":
        conn.execute(
            # (table is a constant in this file: nothing typed reaches it)
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT MAX(id) FROM {table}))")
        )


def _baseline(conn: Connection) -> None:
    """Schema 1 is the layout v0.11.0 shipped, brought up to date by the
    create/add-column pass that runs before migrations. Nothing to move."""


def _library_folders(conn: Connection) -> None:
    """Several library folders: folder 1 is the install's own library folder
    (path NULL, so it keeps following ARCADARR_LIBRARY_DIR or the wizard's
    folder). The table and the nullable library_folder_id columns on game
    and platform come from the create/add-column pass. No file moves."""
    if not conn.execute(text("SELECT COUNT(*) FROM library_folders WHERE id = 1")).scalar():
        conn.execute(
            text(
                "INSERT INTO library_folders (id, name, path, read_only, created_at) "
                "VALUES (1, 'Main', NULL, :no, CURRENT_TIMESTAMP)"
            ),
            # A bound False, not 0: Postgres's boolean won't take a number.
            {"no": False},
        )
        _after_own_id(conn, "library_folders")


def _folder_empty_confirmed(conn: Connection) -> None:
    """library_folders.empty_confirmed: the admin said an empty folder really
    is empty. The column is added by the create/add-column pass before this
    runs; the number makes the upgrade take its backup first. Nothing to
    move."""
    if "empty_confirmed" not in _columns(conn, "library_folders"):
        conn.execute(text("ALTER TABLE library_folders ADD COLUMN empty_confirmed BOOLEAN"))


def _user_language(conn: Connection) -> None:
    """users.language: the language each person reads Arcadarr in (empty
    follows the browser). Nothing to move."""
    if "language" not in _columns(conn, "users"):
        conn.execute(text("ALTER TABLE users ADD COLUMN language VARCHAR(16)"))


def _users(conn: Connection) -> None:
    """People who sign in (roles). Today's single account becomes user 1,
    "admin", an Admin, with the same password. The old
    ``security.password_hash`` setting stays, so an older build still signs
    in after a rollback (security.py keeps it in step with user 1). The
    tables come from the create/add-column pass."""
    if conn.execute(text("SELECT COUNT(*) FROM users")).scalar():
        return
    row = conn.execute(text("SELECT value FROM setting WHERE key = 'security.password_hash'")).first()
    hashed = row[0] if row and row[0] else None
    if not hashed:
        return  # no account yet: the first-run screen makes the first admin
    conn.execute(
        text(
            "INSERT INTO users (id, username, username_key, password_hash, role, session_version, "
            "created_at) "
            "VALUES (1, 'admin', 'admin', :h, 'admin', 1, CURRENT_TIMESTAMP)"
        ),
        {"h": hashed},
    )
    _after_own_id(conn, "users")


MIGRATIONS: list[tuple[int, str, Callable[[Connection], None]]] = [
    (1, "baseline (v0.11.0 layout)", _baseline),
    (2, "several library folders", _library_folders),
    (3, "a library folder can be marked really empty", _folder_empty_confirmed),
    (4, "people who sign in: Admin and User", _users),
    (5, "each person's language", _user_language),
]


class StartupProblem(RuntimeError):
    """A reason the database can't be opened. ``kind`` names it for the
    API; ``title`` and ``steps`` are what the problem page shows."""

    kind = "startup_problem"
    title = "Arcadarr can't open its database"
    steps: tuple[str, ...] = ()

    def public_detail(self) -> str:
        """What the problem page may show anyone who opens it. The full
        reason can hold paths, so it goes to the logs only."""
        return "The reason is in the logs."


class NewerSchemaError(StartupProblem):
    """The database was made by a newer Arcadarr than this one."""

    kind = "newer_database"
    title = "This database is from a newer Arcadarr"

    found: int = 0
    known: int = 0

    def public_detail(self) -> str:
        return (
            f"Its schema version is {self.found}; this Arcadarr knows up to {self.known}. "
            "Nothing in it was changed."
        )

    steps = (
        "To keep this database, install the newer Arcadarr again (the version that last opened it).",
        "To use this version instead, restore a backup made by it: stop Arcadarr, run "
        "arcadarr restore <backup file> (backups are in the backups folder of the data folder), "
        "then start Arcadarr again.",
    )


class UpgradeBackupError(StartupProblem):
    """The backup before an upgrade couldn't be made, so nothing ran."""

    kind = "upgrade_backup_failed"
    title = "Arcadarr couldn't back up its database before upgrading it"

    def public_detail(self) -> str:
        return "Nothing in the database was changed. The reason is in the logs."

    steps = (
        "Make sure the disk holding the data folder has free space and that Arcadarr can write "
        "to its backups folder.",
        "Start Arcadarr again. It makes the backup, then upgrades.",
    )


class UpgradeFailedError(StartupProblem):
    """A step of the upgrade failed. The backup taken before it is named."""

    kind = "upgrade_failed"
    title = "The database upgrade didn't finish"
    backup_name: str | None = None

    def public_detail(self) -> str:
        saved = (
            f"The database from before the upgrade is saved as {self.backup_name} in the backups folder. "
            if self.backup_name
            else ""
        )
        return saved + "The reason is in the logs."

    steps = (
        "Look at the logs (logs/arcadarr.log in the data folder) for the reason, and report it on GitHub.",
        "To go back to the version you had: install it again, stop Arcadarr, run "
        "arcadarr restore <the backup named above>, then start Arcadarr again.",
    )


def latest_version() -> int:
    return max((n for n, _, _ in MIGRATIONS), default=0)


def current_version(engine: Engine) -> int:
    """The database's schema version; 0 before any migration ran. Reads
    only, so a database from a newer Arcadarr is left exactly as it is."""
    from sqlalchemy import inspect

    if not inspect(engine).has_table(schema_migrations.name):
        return 0
    with engine.connect() as conn:
        return conn.execute(select(func.max(schema_migrations.c.version))).scalar() or 0


def check_not_newer(version: int) -> None:
    if version > latest_version():
        err = NewerSchemaError(
            f"This database has schema version {version}, made by a newer Arcadarr; "
            f"this version knows up to {latest_version()}. Upgrade Arcadarr, or restore "
            "a backup made by this version."
        )
        err.found, err.known = version, latest_version()
        raise err


def run(engine: Engine) -> list[int]:
    """Apply pending migrations in order. Returns the numbers applied."""
    numbers = [n for n, _, _ in MIGRATIONS]
    assert numbers == sorted(set(numbers)), "migration numbers must be unique and in order"
    version = current_version(engine)
    check_not_newer(version)
    _meta.create_all(engine, tables=[schema_migrations])
    applied: list[int] = []
    for number, name, fn in MIGRATIONS:
        if number <= version:
            continue
        with engine.begin() as conn:  # each in its own transaction
            fn(conn)
            conn.execute(
                schema_migrations.insert().values(
                    version=number, name=name, applied_at=datetime.now(UTC).isoformat()
                )
            )
        applied.append(number)
        # One line each: the first thing to look for after an upgrade.
        logging.getLogger("arcadarr").info("Database migration %d done: %s", number, name)
    if not applied:
        logging.getLogger("arcadarr").info("Database is up to date (migration %d)", version)
    return applied


def history(engine: Engine) -> list[dict]:
    _meta.create_all(engine, tables=[schema_migrations])
    with engine.connect() as conn:
        rows = conn.execute(select(schema_migrations).order_by(schema_migrations.c.version)).all()
    return [dict(r._mapping) for r in rows]
