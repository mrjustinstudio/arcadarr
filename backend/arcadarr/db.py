"""SQLAlchemy engine + session factory + schema bootstrap.

The engine is a module-level singleton built on first access. Tests
reset it via the ``reset_db`` fixture in ``tests/conftest.py``.

``init_db`` runs ``create_all`` and then ``_add_missing_columns`` —
forward-only nullable column migration. It introspects each mapped
table and ``ALTER TABLE ADD COLUMN``s any nullable column missing from
the live schema. NOT NULL columns, type changes, and renames need
explicit handling.
"""

from __future__ import annotations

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
            _engine = create_engine(url, future=True)  # one shared connection; no pool to size
        elif url.startswith("sqlite"):
            _engine = create_engine(url, future=True, pool_size=20, max_overflow=60)
        else:
            _engine = create_engine(
                url,
                future=True,
                pool_pre_ping=True,
                pool_size=10,
                max_overflow=40,
            )
    return _engine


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
    """Create tables if missing, then apply forward-only column migration."""
    engine = get_engine()
    Base.metadata.create_all(engine)
    _add_missing_columns(engine)
    _add_missing_indexes(engine)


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
