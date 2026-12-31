"""SQLAlchemy engine + session factory + schema bootstrap.

The engine is a module-level singleton built on first access. Tests
reset it via the ``reset_db`` fixture in ``tests/conftest.py``.

``init_db`` runs ``create_all`` and then ``_add_missing_columns`` —
forward-only nullable column migration. It introspects each mapped
table and ``ALTER TABLE ADD COLUMN``s any nullable column missing from
the live schema. NOT NULL columns, type changes, and renames are
numbered migrations in ``migrations.py``, which ``init_db`` runs last.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from .config import settings
from .models import Base

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _build_url() -> str:
    if settings.database_url:
        # Postgres / MySQL / cloud-managed: caller supplies the full URL.
        # We don't make assumptions about credentials or driver — pass
        # the string straight through to SQLAlchemy.
        return settings.database_url
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{settings.db_path}"


LOCK_WAIT_SECONDS = 10.0

# Every engine Arcadarr makes. hide_parameters: a database error's text leaves
# out the values that were being written, which can be a saved password or key
# (SQLAlchemy otherwise adds "[parameters: ...]" to the message, and tracebacks
# go to the log file, the Logs page and diagnostics).
ENGINE_ARGS = {"future": True, "hide_parameters": True}


def get_engine() -> Engine:
    """Return the module-level engine, creating it lazily."""
    global _engine
    if _engine is None:
        url = _build_url()
        # SQLite needs ``check_same_thread=False`` only when sharing the
        # connection across threads; we use a fresh session per request
        # so we can leave the default.
        #
        # The pool must hold more connections than the worker threads that
        # run requests (40). A request's session is closed on a worker
        # thread after it answers; with fewer connections than threads, a
        # burst (a page of game covers) filled every thread with requests
        # waiting for a connection, the closes couldn't run, and everything
        # stalled until the 30 s pool timeout (live, Dec 12).
        if url.startswith("sqlite") and (":memory:" in url or "mode=memory" in url):
            _engine = create_engine(url, **ENGINE_ARGS)  # one shared connection; no pool to size
        elif url.startswith("sqlite"):
            # A write waits up to LOCK_WAIT_SECONDS for another one to finish
            # (SQLite has one writer at a time; its own default is 5 s), so a
            # busy moment is a short wait, not "database is locked". Not
            # longer: a few upload routes are async and wait on the server's
            # one event loop, and past this the 503 in main.py answers.
            _engine = create_engine(
                url,
                **ENGINE_ARGS,
                pool_size=20,
                max_overflow=60,
                connect_args={"timeout": LOCK_WAIT_SECONDS},
            )
        else:
            _engine = create_engine(
                url,
                **ENGINE_ARGS,
                pool_pre_ping=True,
                pool_size=10,
                max_overflow=40,
                connect_args=_postgres_args(url),
            )
    return _engine


def _postgres_args(url: str) -> dict:
    """Postgres waits for a row another transaction holds for as long as that
    one stays open. Give up after LOCK_WAIT_SECONDS instead, as SQLite does,
    so the person gets "busy, try again" (is_busy) rather than a page that
    never loads. Anything in PGOPTIONS is kept: libpq reads that variable
    only when no options are given."""
    if not url.startswith("postgresql"):
        return {}
    import os

    options = f"-c lock_timeout={int(LOCK_WAIT_SECONDS * 1000)}"
    extra = os.environ.get("PGOPTIONS", "").strip()
    return {"options": f"{options} {extra}".strip()}


# Postgres's codes for "the database made this wait, or let go of it": a lock
# that wasn't free in time (55P03), a deadlock (40P01), two transactions that
# couldn't both go ahead (40001), a statement or idle transaction stopped by a
# time limit (57014, 25P03), the server going away (57P01-57P03), and every
# connection problem (class 08).
BUSY_SQLSTATES = frozenset({"55P03", "40P01", "40001", "57014", "25P03", "57P01", "57P02", "57P03"})


def error_words(exc: BaseException) -> str:
    """A database error in a line that's safe to log: Postgres's own summary
    and constraint name, never its DETAIL (the values, see logbuffer.redact)
    or the statement. Other drivers: the first line of the driver's text."""
    orig = getattr(exc, "orig", None) or exc
    diag = getattr(orig, "diag", None)
    primary = getattr(diag, "message_primary", None) if diag is not None else None
    if primary:
        constraint = getattr(diag, "constraint_name", None)
        return f"{primary} ({constraint})" if constraint else primary
    return (str(orig).strip().splitlines() or [type(orig).__name__])[0]


def is_busy(exc: BaseException) -> bool:
    """True when a database error means "busy, or briefly gone: try again",
    on SQLite (a locked file) or Postgres (BUSY_SQLSTATES, a lost connection,
    or no free connection in the pool)."""
    from sqlalchemy import exc as sa_exc

    if isinstance(exc, sa_exc.TimeoutError):  # every pooled connection in use
        return True
    if not isinstance(exc, sa_exc.DBAPIError):
        return False
    if exc.connection_invalidated:
        return True
    orig = exc.orig if exc.orig is not None else exc
    if "database is locked" in str(orig):
        return True
    state = getattr(orig, "sqlstate", None) or ""
    return state in BUSY_SQLSTATES or state.startswith("08")


def SessionLocal() -> Session:
    """Open a new session bound to the module engine."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False, future=True)
    return _session_factory()


def reset_engine() -> None:
    """Drop the cached engine and session factory. Test-only helper."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def init_db() -> None:
    """Bring the database up to date: create missing tables, add missing
    nullable columns and indexes, then run pending numbered migrations
    (migrations.py). Refuses a database made by a newer Arcadarr."""
    from . import migrations

    engine = get_engine()
    # Check before touching anything, so a newer database is left as it is.
    version = migrations.current_version(engine)
    migrations.check_not_newer(version)
    backup_name = _backup_before_upgrade(engine, version)
    try:
        Base.metadata.create_all(engine)
        _add_missing_columns(engine)
        _add_missing_indexes(engine)
        migrations.run(engine)
        # Folder 1 always exists, so nothing that only reads ever has to make it.
        from .services import library_folders

        library_folders.make_main(engine)
    except Exception as exc:
        if backup_name is None:
            raise
        failed = migrations.UpgradeFailedError(
            f"The upgrade stopped with: {exc}. The database from before is saved as "
            f"{backup_name} in the backups folder."
        )
        failed.backup_name = backup_name
        raise failed from exc
    _record_version(engine)


# The Arcadarr version that last opened the database, so the next start
# can tell an upgrade apart from a restart.
LAST_VERSION_KEY = "app.last_version"


def _has_data(engine: Engine) -> bool:
    """An existing Arcadarr database, as opposed to a brand-new one."""
    return inspect(engine).has_table("game")


def _stored_version(engine: Engine) -> str | None:
    if not inspect(engine).has_table("setting"):
        return None
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT value FROM setting WHERE key = :k"), {"k": LAST_VERSION_KEY}
        ).scalar()


def _record_version(engine: Engine) -> None:
    from . import __version__

    if _stored_version(engine) == __version__:
        return
    from . import runtime_config

    runtime_config.set_value(LAST_VERSION_KEY, __version__)


def _backup_before_upgrade(engine: Engine, version: int) -> str | None:
    """Back up an existing database before this version changes it: when
    numbered migrations are pending, or another Arcadarr version opened it
    last (that version's columns and indexes may be added). Returns the
    backup's name, or None when there was nothing to back up. Raises
    ``UpgradeBackupError`` when the backup fails, before anything changed."""
    from . import __version__, migrations

    if not _has_data(engine):
        return None
    last = _stored_version(engine)
    if version >= migrations.latest_version() and last == __version__:
        return None
    from .services import backup

    # A start that failed part way never records the new version, so the
    # next start would back up the half-upgraded database. Keep the copy
    # from the first attempt instead: it's the one to go back to, and
    # fresh copies would push it out of the kept three.
    earlier = backup.find_before_upgrade(last or "", __version__)
    if earlier is not None:
        import logging

        logging.getLogger("arcadarr").info("Already backed up before this upgrade: %s", earlier)
        return earlier
    try:
        summary = backup.run_backup(before_upgrade_from=last or "")
    except Exception as exc:  # disk full, folder not writable, a damaged file
        raise migrations.UpgradeBackupError(
            f"The backup failed with: {exc}. Nothing in the database was changed."
        ) from exc
    if summary.get("skipped"):
        # An external database (Postgres): its own dump tools back it up.
        import logging

        logging.getLogger("arcadarr").warning(
            "Upgrading the database without a backup: %s. Back it up with its own tools.",
            summary.get("skip_reason") or "no database file",
        )
        return None
    name = Path(summary["path"]).name
    import logging

    logging.getLogger("arcadarr").info("Backed up the database before upgrading it: %s", name)
    return name


def _quote(engine: Engine, identifier: str) -> str:
    """Dialect-aware identifier quoting. Always quotes — required for
    DDL strings we hand to ``text()`` since SQLAlchemy's auto-quoter
    only kicks in via the compiler. Postgres + SQLite both accept the
    standard double-quote form; MySQL uses backticks via its preparer."""
    preparer = engine.dialect.identifier_preparer
    return preparer.quote_identifier(identifier)


def _add_missing_columns(engine: Engine) -> None:
    """For each mapped table, ALTER TABLE ADD COLUMN any nullable column
    missing from the live schema.

    Skipped:
    - NOT NULL columns (would require a default value or backfill)
    - Columns whose type can't be rendered to a literal DDL string
    """
    insp = inspect(engine)
    dialect = engine.dialect

    for table in Base.metadata.tables.values():
        if not insp.has_table(table.name):
            continue
        existing = {c["name"] for c in insp.get_columns(table.name)}

        for column in table.columns:
            if column.name in existing:
                continue
            if not column.nullable:
                continue

            type_sql = column.type.compile(dialect=dialect)
            stmt = (
                f"ALTER TABLE {_quote(engine, table.name)} "
                f"ADD COLUMN {_quote(engine, column.name)} {type_sql}"
            )
            with engine.begin() as conn:
                # (table, column and type all come from Arcadarr's own models
                # in Base.metadata, quoted; nothing typed reaches this)
                # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
                conn.execute(text(stmt))


def _add_missing_indexes(engine: Engine) -> None:
    """Create any mapped index missing from an existing table.

    ``create_all`` only builds indexes together with a new table, so an
    index added to a model later (edition.game_id, which the RetroCouch
    game lists lean on) would never reach an existing database without this.
    """
    insp = inspect(engine)
    for table in Base.metadata.tables.values():
        if not insp.has_table(table.name):
            continue
        existing = {ix["name"] for ix in insp.get_indexes(table.name)}
        for index in table.indexes:
            if index.name and index.name not in existing:
                index.create(engine, checkfirst=True)
