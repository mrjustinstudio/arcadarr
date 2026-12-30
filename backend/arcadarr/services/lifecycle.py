"""Restart and shut down from the web app (DESIGN-RULES B1.4).

Work that moves or copies files, or writes many rows at once, runs inside
``busy("what")``. A restart or shut-down first stops the library scan
between files, then waits (up to ``WAIT_SECONDS``) for every busy section
to finish, and only then asks the server to stop. The server stops the
normal way: open requests finish and the background loops are cancelled.

In a container the app only exits on restart, and the container's restart
policy (``unless-stopped`` in our compose file) starts it again. That is
also why the web app offers no Shut down there: it would come straight
back. Run on its own (Windows, Mac, Linux), a restart starts the same
command again once the server has stopped.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import os
import sys
import threading
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger(__name__)

# How long a restart waits for running work before stopping anyway.
WAIT_SECONDS = 120.0

_cond = threading.Condition()
_running: Counter[str] = Counter()

# Set by the server runner (main._serve) so a stop is graceful on every
# platform: uvicorn finishes open requests and runs the app's shutdown.
server = None
# What was asked for: None, "restart" or "shutdown". Read by main._serve
# after the server has stopped.
requested: str | None = None
_stopping = False


@contextmanager
def busy(what: str):
    """Mark a stretch of work a restart must wait for."""
    with _cond:
        _running[what] += 1
    try:
        yield
    finally:
        with _cond:
            _running[what] -= 1
            if _running[what] <= 0:
                del _running[what]
            _cond.notify_all()


def busy_work(what: str):
    """``busy`` as a decorator."""

    def wrap(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            with busy(what):
                return fn(*args, **kwargs)

        return inner

    return wrap


def running() -> list[str]:
    """What is busy now, for the log and the API."""
    with _cond:
        return sorted(_running)


def wait_idle(timeout: float = WAIT_SECONDS) -> list[str]:
    """Wait until nothing is busy. Returns what was still busy at the end."""
    with _cond:
        _cond.wait_for(lambda: not _running, timeout=timeout)
        return sorted(_running)


def in_container() -> bool:
    """Running in Docker or Podman (the image sets no flag of its own)."""
    if os.environ.get("ARCADARR_IN_CONTAINER", "").strip().lower() in ("1", "true", "yes"):
        return True
    return Path("/.dockerenv").exists() or Path("/run/.containerenv").exists()


def can_shut_down() -> bool:
    return not in_container()


def stopping() -> bool:
    return _stopping


async def stop(action: str, *, delay: float = 0.5) -> None:
    """Wait for running work, then stop the server. ``action`` is
    "restart" or "shutdown"."""
    global requested, _stopping
    if _stopping:
        return
    _stopping = True
    requested = action
    log.warning("%s asked for from the web app", "Restart" if action == "restart" else "Shut down")
    # Let the answer reach the browser first.
    await asyncio.sleep(delay)
    from . import library_scan

    library_scan.stop()
    busy_now = running()
    if busy_now:
        log.warning("Waiting for running work to finish first: %s", ", ".join(busy_now))
    left = await asyncio.to_thread(wait_idle, WAIT_SECONDS)
    if left:
        log.warning("Stopping after %.0f s although still running: %s", WAIT_SECONDS, ", ".join(left))
    if server is not None:
        server.should_exit = True
    else:  # pragma: no cover - only without main._serve (tests patch stop)
        log.warning("No server handle; can't stop from here")


def restart_command() -> list[str]:
    """The command that started this process, to start it again."""
    return [sys.executable, *sys.orig_argv[1:]]


def after_server_stopped() -> None:
    """Called by main._serve when the server has stopped. Starts the app
    again for a restart, unless the container does that."""
    if requested != "restart" or in_container():
        return
    # Starting again replaces this process without the normal exit, which
    # would cut off work begun after the first wait (a queue check that
    # started an import just before the loops were stopped).
    left = wait_idle(WAIT_SECONDS)
    if left:
        log.warning("Starting again although still running: %s", ", ".join(left))
    cmd = restart_command()
    log.warning("Starting again")
    logging.shutdown()
    os.execv(cmd[0], cmd)  # pragma: no cover - replaces the process
