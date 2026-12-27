"""Typed reads of runtime settings that have no environment default.

``runtime_config.get_with_fallback`` returns the stored string for keys that
aren't on ``config.settings`` (dotted keys such as
``download_care.stalled_hours``). These helpers parse that string, clamp it,
and fall back to the default when it's missing or unreadable.
"""

from __future__ import annotations

from .. import runtime_config


def _raw(key: str):
    return runtime_config.get_with_fallback(key, None)


def get_int(key: str, default: int, *, lo: int | None = None, hi: int | None = None) -> int:
    raw = _raw(key)
    try:
        value = int(float(raw)) if raw not in (None, "") else default
    except (TypeError, ValueError):
        value = default
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def get_float(key: str, default: float, *, lo: float | None = None, hi: float | None = None) -> float:
    raw = _raw(key)
    try:
        value = float(raw) if raw not in (None, "") else default
    except (TypeError, ValueError):
        value = default
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def get_bool(key: str, default: bool) -> bool:
    raw = _raw(key)
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def get_str(key: str, default: str = "") -> str:
    raw = _raw(key)
    return default if raw is None else str(raw)
