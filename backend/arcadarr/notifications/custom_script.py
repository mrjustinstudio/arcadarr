"""Custom Script channel: run a program of yours on every event.

Like Radarr's Custom Script connection. The program gets the event in
environment variables, nothing on the command line:

- ``arcadarr_eventtype``: ``Test``, ``Imported``, ``ImportFailed``,
  ``GrabFailed``, ``Discovered``, ``LibraryAuditAlert``, ``BadDumpDetected``
- ``arcadarr_event``: the event's own name (``imported`` ...)
- ``arcadarr_<key>`` for each detail (``arcadarr_title``,
  ``arcadarr_platform``, ``arcadarr_path`` ...), when present
- ``arcadarr_message``: the one-line summary

It must be an absolute path to an executable file, and finish within
``TIMEOUT_SECONDS``; a non-zero exit counts as failed. Whoever can change
Arcadarr's settings can choose the program, as in Radarr: keep the API key
and sign-in safe.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

from .. import runtime_config
from ..words import tr
from .base import render_default_text

PATH_KEY = "notifications.custom_script.path"

SETTINGS_KEYS = (PATH_KEY,)
SECRET_SETTINGS: tuple[str, ...] = ()

TIMEOUT_SECONDS = 30


def _event_type(event: str) -> str:
    return "".join(part.capitalize() for part in event.split("_"))


class CustomScriptChannel:
    name = "custom_script"

    def __init__(self, path: str, *, timeout: float = TIMEOUT_SECONDS):
        self.path = path
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> CustomScriptChannel | None:
        path = runtime_config.get_with_fallback(PATH_KEY)
        if not path:
            return None
        return cls(str(path))

    def _check(self) -> str | None:
        p = Path(self.path)
        if not p.is_absolute():
            return "The script path must be absolute."
        if not p.is_file():
            return f"No such file: {self.path}"
        if os.name != "nt" and not os.access(p, os.X_OK):
            return f"Not executable (chmod +x): {self.path}"
        return None

    def environment(self, event: str, ctx: dict[str, Any]) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.lower().startswith("arcadarr_")}
        env["arcadarr_eventtype"] = _event_type(event)
        env["arcadarr_event"] = event
        env["arcadarr_message"] = render_default_text(event, ctx)
        for key, value in ctx.items():
            if value is None or isinstance(value, (dict, list)):
                continue
            safe = re.sub(r"[^a-z0-9_]", "_", str(key).lower())
            env[f"arcadarr_{safe}"] = str(value)
        return env

    def send(self, event: str, ctx: dict[str, Any]) -> bool:
        problem = self._check()
        if problem:
            raise RuntimeError(problem)
        done = subprocess.run(  # noqa: S603 - the operator's own program, no shell
            [self.path],
            env=self.environment(event, ctx),
            capture_output=True,
            timeout=self._timeout,
            check=False,
        )
        if done.returncode != 0:
            err = (done.stderr or done.stdout or b"").decode("utf-8", "replace").strip()[:200]
            raise RuntimeError(f"Script exited with {done.returncode}: {err}")
        return True

    def test(self) -> tuple[bool, str]:
        try:
            self.send("test", {"title": "Arcadarr", "message": "Test from Settings."})
            return True, tr("The script ran and exited with 0.")
        except subprocess.TimeoutExpired:
            return False, tr("The script took longer than {timeout} seconds.", timeout=int(self._timeout))
        except Exception as e:
            return False, str(e)
