"""Events bus + /ws/events smoke."""

from __future__ import annotations

import asyncio
import threading

import pytest

from arcadarr.services import events as events_bus


@pytest.fixture(autouse=True)
def fresh_bus():
    yield
    # Reset subscriber list between tests so leaks from one don't bleed.
    events_bus.bus._subscribers = []
    events_bus.bus._loop = None


@pytest.mark.asyncio
async def test_publish_with_no_subscribers_is_noop():
    events_bus.bus.publish("noop")  # should not raise


@pytest.mark.asyncio
async def test_subscribe_receives_published_events():
    received: list = []

    async def consumer():
        async for evt in events_bus.bus.subscribe():
            received.append(evt)
            if len(received) >= 2:
                return

    task = asyncio.create_task(consumer())
    await asyncio.sleep(0.05)
    events_bus.bus.publish("imported", {"title": "Mario"})
    events_bus.bus.publish("library_changed", {"reason": "test"})
    await asyncio.wait_for(task, timeout=1.0)

    assert received[0].event == "imported"
    assert received[0].payload == {"title": "Mario"}
    assert received[1].event == "library_changed"


@pytest.mark.asyncio
async def test_publish_from_other_thread_lands_in_subscriber():
    """Bus publishing from a worker thread should still deliver via
    call_soon_threadsafe."""
    loop = asyncio.get_running_loop()
    events_bus.bus.attach_loop(loop)

    received: list = []

    async def consumer():
        async for evt in events_bus.bus.subscribe():
            received.append(evt)
            return

    task = asyncio.create_task(consumer())
    await asyncio.sleep(0.05)

    def worker():
        events_bus.bus.publish("from_thread", {"k": 1})

    threading.Thread(target=worker).start()
    await asyncio.wait_for(task, timeout=1.0)
    assert received[0].event == "from_thread"
    assert received[0].payload == {"k": 1}


@pytest.mark.asyncio
async def test_subscriber_count_tracks_lifecycle():
    assert events_bus.bus.subscriber_count == 0

    # Use the async iterator directly so we can deterministically aclose
    # it — async generators don't run their finally blocks just because
    # a consumer task exited.
    it = events_bus.bus.subscribe()
    task = asyncio.create_task(it.__anext__())
    await asyncio.sleep(0.05)
    assert events_bus.bus.subscriber_count == 1

    events_bus.bus.publish("x")
    await asyncio.wait_for(task, timeout=1.0)
    await it.aclose()
    assert events_bus.bus.subscriber_count == 0


def test_event_to_dict_round_trip():
    e = events_bus.Event(event="test", payload={"a": 1})
    d = events_bus.event_to_dict(e)
    assert d["event"] == "test"
    assert d["payload"] == {"a": 1}
    assert "ts" in d


def test_websocket_endpoint_streams_events(client):
    """Smoke test — connect to /ws/events, fire publish, receive frame."""
    with client.websocket_connect("/ws/events") as ws:
        # Tiny pause so the subscriber attaches before we publish.
        import time

        time.sleep(0.05)
        events_bus.bus.publish("smoke", {"hello": "world"})
        msg = ws.receive_json()
        assert msg["event"] == "smoke"
        assert msg["payload"] == {"hello": "world"}
