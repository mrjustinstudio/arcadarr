"""Fire-and-forget notification fan-out.

``emit`` is the only entry point business code should call. It accepts
a primitive-only ``ctx`` (strings / ints / bools / None) — the
underlying delivery may run after the originating session closes, so
ORM rows must be pre-rendered to plain values before being passed in.

Delivery runs in a small thread pool so an unreachable Discord webhook
doesn't slow down the import pipeline. Tests can call ``emit_sync``
to bypass the pool and assert results inline.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from typing import Any

from .. import notifications

_executor: ThreadPoolExecutor | None = None
_lock = Lock()


def _pool() -> ThreadPoolExecutor:
    global _executor
    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="arcadarr-notify")
        return _executor


def emit(event: str, **ctx: Any) -> None:
    """Schedule ``event`` for delivery to every configured channel.

    Returns immediately. Failures are isolated per-channel and silently
    swallowed so a misconfigured channel can't cascade.
    """
    _pool().submit(notifications.dispatch, event, dict(ctx))


def emit_sync(event: str, **ctx: Any) -> dict[str, bool]:
    """Synchronous variant — used by the API's "send test" endpoint and
    by tests that need to assert delivery."""
    return notifications.dispatch(event, dict(ctx))


def shutdown(timeout: float | None = None) -> None:
    """Cleanly drain the pool. Called from the FastAPI lifespan."""
    global _executor
    with _lock:
        if _executor is None:
            return
        _executor.shutdown(wait=True, cancel_futures=False)
        _executor = None
