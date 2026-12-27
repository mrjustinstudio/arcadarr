"""Tunable loop intervals.

Defaults from CLAUDE.md, clamped to bounds. Operators can override via
``runtime_config`` (Settings → Schedules) without restarting.
"""

from __future__ import annotations

from .. import runtime_config

DEFAULTS: dict[str, int] = {
    "queue_watcher": 30,
    "grab_sweep": 30 * 60,
    "discovery": 6 * 3600,
    "rescan": 24 * 3600,
    "backup": 24 * 3600,
    "library_audit": 7 * 24 * 3600,
    "digest": 24 * 3600,
    "dat_fetcher": 24 * 3600,
    "import_lists": 6 * 3600,
}

BOUNDS: dict[str, tuple[int, int]] = {
    "queue_watcher": (5, 5 * 60),
    "grab_sweep": (60, 24 * 3600),
    "discovery": (5 * 60, 7 * 24 * 3600),
    "rescan": (3600, 7 * 24 * 3600),
    "backup": (3600, 7 * 24 * 3600),
    "library_audit": (3600, 30 * 24 * 3600),
    "digest": (60, 7 * 24 * 3600),
    "dat_fetcher": (3600, 30 * 24 * 3600),
    "import_lists": (15 * 60, 7 * 24 * 3600),
}

ENABLED_KEYS: dict[str, str] = {
    "queue_watcher": "loops.queue_watcher.enabled",
    "grab_sweep": "loops.grab_sweep.enabled",
    "discovery": "loops.discovery.enabled",
    "rescan": "loops.rescan.enabled",
    "backup": "loops.backup.enabled",
    "library_audit": "loops.library_audit.enabled",
    "digest": "loops.digest.enabled",
    "dat_fetcher": "loops.dat_fetcher.enabled",
    "import_lists": "loops.import_lists.enabled",
}


def get_interval(loop_name: str) -> int:
    """Return the configured interval (seconds) clamped to bounds."""
    raw = runtime_config.get_with_fallback(f"schedules.{loop_name}")
    default = DEFAULTS[loop_name]
    try:
        value = int(raw) if raw is not None else default
    except (TypeError, ValueError):
        value = default
    lo, hi = BOUNDS[loop_name]
    return max(lo, min(hi, value))


def is_enabled(loop_name: str) -> bool:
    key = ENABLED_KEYS.get(loop_name)
    if key is None:
        return True
    raw = runtime_config.get_with_fallback(key)
    if raw is None:
        return False  # opt-in: loops are off until the operator enables them
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}
