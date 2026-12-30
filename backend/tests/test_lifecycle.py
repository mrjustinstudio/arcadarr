"""Restart and Shut down from the account menu (DESIGN-RULES B1.4)."""

import asyncio
import threading
import time

import pytest

from arcadarr.services import lifecycle


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(lifecycle, "requested", None)
    monkeypatch.setattr(lifecycle, "_stopping", False)
    monkeypatch.setattr(lifecycle, "server", None)
    monkeypatch.delenv("ARCADARR_IN_CONTAINER", raising=False)
    yield


def test_busy_counts_and_wait_idle_waits_for_it():
    done = threading.Event()

    def work():
        with lifecycle.busy("import"):
            time.sleep(0.2)
        done.set()

    t = threading.Thread(target=work)
    t.start()
    time.sleep(0.05)
    assert lifecycle.running() == ["import"]
    assert lifecycle.wait_idle(timeout=5) == []
    assert done.is_set()
    t.join()


def test_wait_idle_gives_up_after_the_time_limit():
    with lifecycle.busy("backup"):
        assert lifecycle.wait_idle(timeout=0.05) == ["backup"]
    assert lifecycle.running() == []


def test_busy_work_decorator_releases_on_error():
    @lifecycle.busy_work("gamelist.xml")
    def boom():
        assert lifecycle.running() == ["gamelist.xml"]
        raise ValueError("x")

    with pytest.raises(ValueError):
        boom()
    assert lifecycle.running() == []


def test_container_flag(monkeypatch):
    monkeypatch.setenv("ARCADARR_IN_CONTAINER", "1")
    assert lifecycle.in_container() is True
    assert lifecycle.can_shut_down() is False


def test_stop_waits_for_running_work_then_stops_the_server(monkeypatch):
    class FakeServer:
        should_exit = False

    server = FakeServer()
    monkeypatch.setattr(lifecycle, "server", server)
    stopped_scan = []
    from arcadarr.services import library_scan

    monkeypatch.setattr(library_scan, "stop", lambda: stopped_scan.append(True))

    seen_exit_while_busy = []

    def work():
        with lifecycle.busy("import"):
            time.sleep(0.3)
            seen_exit_while_busy.append(server.should_exit)

    t = threading.Thread(target=work)
    t.start()
    time.sleep(0.05)
    asyncio.run(lifecycle.stop("restart", delay=0))
    t.join()
    assert seen_exit_while_busy == [False]  # not stopped mid-import
    assert server.should_exit is True
    assert stopped_scan == [True]
    assert lifecycle.requested == "restart"


def test_restart_starts_the_same_command_again_outside_a_container(monkeypatch):
    calls = []
    monkeypatch.setattr(lifecycle.os, "execv", lambda exe, argv: calls.append((exe, argv)))
    monkeypatch.setattr(lifecycle, "in_container", lambda: False)
    monkeypatch.setattr(lifecycle, "requested", "restart")
    lifecycle.after_server_stopped()
    assert calls == [(lifecycle.restart_command()[0], lifecycle.restart_command())]


def test_restart_waits_again_before_starting_over(monkeypatch):
    order = []
    monkeypatch.setattr(lifecycle, "wait_idle", lambda timeout: order.append("wait") or [])
    monkeypatch.setattr(lifecycle.os, "execv", lambda *a: order.append("exec"))
    monkeypatch.setattr(lifecycle, "in_container", lambda: False)
    monkeypatch.setattr(lifecycle, "requested", "restart")
    lifecycle.after_server_stopped()
    assert order == ["wait", "exec"]


def test_restart_in_a_container_only_exits(monkeypatch):
    calls = []
    monkeypatch.setattr(lifecycle.os, "execv", lambda *a: calls.append(a))
    monkeypatch.setattr(lifecycle, "in_container", lambda: True)
    monkeypatch.setattr(lifecycle, "requested", "restart")
    lifecycle.after_server_stopped()
    monkeypatch.setattr(lifecycle, "in_container", lambda: False)
    monkeypatch.setattr(lifecycle, "requested", "shutdown")
    lifecycle.after_server_stopped()
    assert calls == []


def test_lifecycle_endpoint_and_restart(client, monkeypatch):
    asked = []

    async def fake_stop(action, **_):
        asked.append(action)

    monkeypatch.setattr(lifecycle, "stop", fake_stop)
    monkeypatch.setattr(lifecycle, "in_container", lambda: False)
    state = client.get("/api/system/lifecycle").json()
    assert state == {"can_shut_down": True, "in_container": False, "stopping": False, "busy": []}
    r = client.post("/api/system/restart")
    assert r.status_code == 200
    assert r.json()["status"] == "restarting"
    assert asked == ["restart"]


def test_no_shut_down_in_a_container(client, monkeypatch):
    asked = []

    async def fake_stop(action, **_):
        asked.append(action)

    monkeypatch.setattr(lifecycle, "stop", fake_stop)
    monkeypatch.setattr(lifecycle, "in_container", lambda: True)
    assert client.get("/api/system/lifecycle").json()["can_shut_down"] is False
    r = client.post("/api/system/shutdown")
    assert r.status_code == 409
    assert "Stop the container" in r.json()["detail"]
    assert asked == []
