"""DB-backed key/value config that the UI can override at runtime.

Resolution order for ``get_with_fallback(key, default)``:

1. ``Setting`` table — if the row exists and has a non-null value
2. Matching attribute on ``config.settings`` (env-derived)
3. The ``default`` argument

Stored values are coerced from string back to int / float / bool when
the env-default is one of those types, so callers don't need to know
whether the value came from the DB or the environment.

``overriding(values)`` puts typed-but-unsaved values in front of the
Setting table for the current request only, so a Test button checks what
is in the form, not what was saved (DESIGN-RULES A4.4). Nothing is
written. An empty value there reads as "not set", as Save would make it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from .config import settings as _env_settings
from .db import SessionLocal
from .models import Setting

_MISSING = object()

# Typed values a Test is running with; None outside one. A ContextVar, so
# one request's values never leak into another (or into the loops).
_overrides: ContextVar[dict[str, Any] | None] = ContextVar("runtime_config_overrides", default=None)


@contextmanager
def overriding(values: dict[str, Any]) -> Iterator[None]:
    """Read ``values`` in place of the saved settings inside the block."""
    token = _overrides.set(dict(values))
    try:
        yield
    finally:
        _overrides.reset(token)


def overriding_active() -> bool:
    """True inside ``overriding``: a Test with typed values. Code that
    caches something derived from settings (IGDB's token) neither reads
    nor writes that cache then, so the typed values are really checked and
    nothing is saved."""
    return _overrides.get() is not None


def _coerce(value: str, like: Any) -> Any:
    """Coerce a stringly-stored value to match the type of ``like``."""
    if isinstance(like, bool):
        return value.lower() in {"1", "true", "yes", "on"}
    if isinstance(like, int) and not isinstance(like, bool):
        try:
            return int(value)
        except ValueError:
            return value
    if isinstance(like, float):
        try:
            return float(value)
        except ValueError:
            return value
    return value


def get_with_fallback(key: str, default: Any = _MISSING) -> Any:
    """Read ``key`` from the Setting table, falling back to env settings."""
    overrides = _overrides.get()
    if overrides is not None and key in overrides:
        value = overrides[key]
        if value is not None and value != "":
            env_default = getattr(_env_settings, key, _MISSING)
            # Stored as text, as set_value would store it.
            text = str(value).lower() if isinstance(value, bool) else str(value)
            return _coerce(text, env_default) if env_default is not _MISSING else text
        # Cleared in the form: as if not set, which is what Save would do.
        if hasattr(_env_settings, key):
            return getattr(_env_settings, key)
        return None if default is _MISSING else default
    with SessionLocal() as s:
        row = s.get(Setting, key)
        if row is not None and row.value is not None:
            env_default = getattr(_env_settings, key, _MISSING)
            if env_default is not _MISSING:
                return _coerce(row.value, env_default)
            return row.value

    if hasattr(_env_settings, key):
        return getattr(_env_settings, key)

    if default is _MISSING:
        return None
    return default


def write(session, values: dict[str, Any]) -> None:
    """Save every key in ``values`` in the caller's transaction (it commits):
    None removes a key, anything else is stored as text. One statement per
    kind, so two saves of the same key at once can't clash (upsert.py)."""
    from sqlalchemy import delete as sql_delete

    from .models import _utcnow
    from .upsert import insert

    now = _utcnow()
    rows = [{"key": k, "value": str(v), "updated_at": now} for k, v in values.items() if v is not None]
    gone = [k for k, v in values.items() if v is None]
    if rows:
        stmt = insert(session, Setting).values(rows)
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=[Setting.key],
                set_={"value": stmt.excluded.value, "updated_at": stmt.excluded.updated_at},
            )
        )
    if gone:
        session.execute(sql_delete(Setting).where(Setting.key.in_(gone)))


def set_value(key: str, value: Any) -> None:
    """Save one key (None removes it)."""
    with SessionLocal() as s:
        write(s, {key: value})
        s.commit()


def delete(key: str) -> None:
    """Remove a Setting row, reverting to env defaults. A plain DELETE: two
    at once don't clash."""
    with SessionLocal() as s:
        write(s, {key: None})
        s.commit()
