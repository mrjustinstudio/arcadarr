"""Failure digest — aggregate ``grab_failed`` into a daily summary.

When the digest is enabled (``loops.digest.enabled = true``), the
discovery loop wakes every ``schedules.digest`` seconds (default 24h)
and emits one ``grab_failed_digest`` notification with the count and
sample reasons. Real-time ``grab_failed`` notifications still fire by
default, but channels can opt to suppress them via
``notifications.<channel>.events.grab_failed = false`` (the standard
event-toggle mechanism).

Storage is process-memory: a small ring of recent failures lives in
this module, written by ``record_grab_failed`` (called from grab_sweep
when it logs a failure). On flush we emit + clear.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from threading import Lock
from typing import Any

KEEP = 200

_buffer: deque[dict[str, Any]] = deque(maxlen=KEEP)
_lock = Lock()


def record_grab_failed(**ctx: Any) -> None:
    with _lock:
        _buffer.append(dict(ctx))


def buffered_count() -> int:
    with _lock:
        return len(_buffer)


def flush() -> dict:
    """Drain the buffer; return a summary dict and emit the digest
    notification + bus event when there's anything to report."""
    from . import events as events_bus
    from . import notifications as notify_service

    with _lock:
        items = list(_buffer)
        _buffer.clear()
    if not items:
        return {"count": 0, "sample": []}

    sample = [it.get("title") or it.get("reason") or "?" for it in items[:5]]
    payload = {
        "count": len(items),
        "sample": sample,
        # primitive only — emit() may run after the originating session
        # closes, so don't include rich objects.
    }
    notify_service.emit(
        "grab_failed_digest",
        title=f"{len(items)} grab failures since last digest",
        count=len(items),
        sample=", ".join(sample),
    )
    events_bus.publish("grab_failed_digest", **payload)
    return payload


def clear() -> None:
    """Test helper."""
    with _lock:
        _buffer.clear()


async def digest_loop() -> None:
    from . import intervals, loop_status

    while True:
        try:
            if intervals.is_enabled("digest"):
                started = time.time()
                summary = await asyncio.to_thread(flush)
                loop_status.record_run(
                    "digest",
                    started_at=started,
                    ok=True,
                    message=f"flushed {summary['count']}",
                    detail=summary,
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            loop_status.record_run("digest", ok=False, message=str(e))

        delay = intervals.get_interval("digest")
        loop_status.schedule_next("digest", time.time() + delay)
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
