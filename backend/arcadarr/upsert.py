"""INSERT ... ON CONFLICT for SQLite and Postgres alike.

"Read the row, then add it if it isn't there" lets two writers at once both
find nothing and both add it: one fails on the unique key (a 500 on a
double-clicked Save, ZAP Dec 31), and on Postgres the failure also spoils the
rest of that transaction. One INSERT ... ON CONFLICT statement can't race.
"""

from __future__ import annotations

from typing import Any


def insert(bind: Any, table: Any):
    """The dialect's own ``insert(table)``, which has on_conflict_do_update
    and on_conflict_do_nothing. ``bind`` is a Session, Connection or Engine."""
    get_bind = getattr(bind, "get_bind", None)
    dialect = (get_bind() if get_bind else bind).dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    else:
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    return dialect_insert(table)
