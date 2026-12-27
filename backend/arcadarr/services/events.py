"""In-process pub/sub for WebSocket real-time updates.

Subscribers are async iterators backed by an ``asyncio.Queue``.
Producers can be sync or async — ``publish`` schedules each delivery
on the asyncio loop via ``call_soon_threadsafe`` so the notification
thread pool can publish without owning a loop.

A subscriber that can't keep up is silently degraded: when its queue
hits the configured cap, new events are dropped *for that subscriber
only*. The UI is expected to use these messages as cache-bust hints,
not authoritative state, and to refetch via REST on (re)connect.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from typing import Any

QUEUE_MAXSIZE = 100


@dataclass
class Event:
    event: str
    payload: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)


class EventBus:
    def __init__(self) -> None:
        self._subscribers: list[asyncio.Queue[Event]] = []
        self._loop: asyncio.AbstractEventLoop | None = None

    def attach_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Called from lifespan so cross-thread publishes can land
        on the correct loop even if no subscribers exist yet."""
        self._loop = loop

    def publish(self, event: str, payload: dict[str, Any] | None = None) -> None:
        """Drop a message onto every subscriber. Safe from any thread."""
        if not self._subscribers:
            return
        msg = Event(event=event, payload=dict(payload or {}))
        loop = self._loop
        for q in list(self._subscribers):
            if loop is None or not loop.is_running():
                # Fall back to a best-effort direct put. Subscribers
                # generally run on the same loop as us in this case.
                with contextlib.suppress(asyncio.QueueFull):
                    q.put_nowait(msg)
                continue
            loop.call_soon_threadsafe(_safe_put, q, msg)

    async def subscribe(self) -> AsyncIterator[Event]:
        """Yield events as they're published. Cleans up the queue on
        cancellation / iteration exit."""
        q: asyncio.Queue[Event] = asyncio.Queue(maxsize=QUEUE_MAXSIZE)
        self._subscribers.append(q)
        try:
            while True:
                yield await q.get()
        finally:
            with contextlib.suppress(ValueError):
                self._subscribers.remove(q)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)


def _safe_put(q: asyncio.Queue, msg: Event) -> None:
    with contextlib.suppress(asyncio.QueueFull):
        q.put_nowait(msg)


bus = EventBus()


def publish(event: str, **payload: Any) -> None:
    """Convenience wrapper used by callers that don't want to import
    the bus directly. Accepts kwargs for ergonomics."""
    bus.publish(event, payload)


def event_to_dict(e: Event) -> dict[str, Any]:
    return asdict(e)


__all__ = ["Event", "EventBus", "bus", "event_to_dict", "publish"]
