"""Per-loop run history for the Schedules panel.

In-memory ring buffer for now. Persisting these to a ``loop_run`` table
lands when the Schedules UI grows beyond "what just happened."
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

KEEP_LAST = 25


@dataclass
class LoopRun:
    started_at: float
    finished_at: float
    ok: bool
    message: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)


_runs: dict[str, deque[LoopRun]] = {}
_next_run_at: dict[str, float] = {}


def _redact(text: str) -> str:
    from .logbuffer import redact

    return redact(text)


def record_run(
    name: str,
    *,
    started_at: float | None = None,
    ok: bool,
    message: str | None = None,
    detail: dict[str, Any] | None = None,
) -> LoopRun:
    finished = time.time()
    run = LoopRun(
        started_at=started_at if started_at is not None else finished,
        finished_at=finished,
        ok=ok,
        # Shown on the Schedules panel; a loop's message is often an error's
        # own text (a saved secret, a Postgres DETAIL): redacted like the log.
        message=_redact(message) if message else message,
        detail=detail or {},
    )
    bucket = _runs.setdefault(name, deque(maxlen=KEEP_LAST))
    bucket.append(run)
    return run


def schedule_next(name: str, when: float) -> None:
    _next_run_at[name] = when


def history(name: str) -> list[LoopRun]:
    return list(_runs.get(name, ()))


def last_run(name: str) -> LoopRun | None:
    bucket = _runs.get(name)
    if not bucket:
        return None
    return bucket[-1]


def next_run(name: str) -> float | None:
    return _next_run_at.get(name)


def clear() -> None:
    _runs.clear()
    _next_run_at.clear()
