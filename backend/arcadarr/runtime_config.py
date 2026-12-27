"""DB-backed key/value config that the UI can override at runtime.

Resolution order for ``get_with_fallback(key, default)``:

1. ``Setting`` table — if the row exists and has a non-null value
2. Matching attribute on ``config.settings`` (env-derived)
3. The ``default`` argument

Stored values are coerced from string back to int / float / bool when
the env-default is one of those types, so callers don't need to know
whether the value came from the DB or the environment.
"""

from __future__ import annotations

from typing import Any

from .config import settings as _env_settings
from .db import SessionLocal
from .models import Setting

_MISSING = object()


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


def set_value(key: str, value: Any) -> None:
    """Upsert a key/value into the Setting table."""
    stored = None if value is None else str(value)
    with SessionLocal() as s:
        row = s.get(Setting, key)
        if row is None:
            s.add(Setting(key=key, value=stored))
        else:
            row.value = stored
        s.commit()


def delete(key: str) -> None:
    """Remove a Setting row, reverting to env defaults."""
    with SessionLocal() as s:
        row = s.get(Setting, key)
        if row is not None:
            s.delete(row)
            s.commit()
