"""Where the ROM library lives.

``ARCADARR_LIBRARY_DIR`` sets it; the Docker image sets it to ``/library``.
A bare-metal install without the variable can pick the folder in the setup
wizard instead: the wizard saves it as ``library.dir`` and it's applied at
start. The environment variable always wins over the saved folder.
"""

from __future__ import annotations

import os
from pathlib import Path

from ..config import settings

LIBRARY_DIR_KEY = "library.dir"


def from_env() -> bool:
    """Is the folder set by ``ARCADARR_LIBRARY_DIR``?"""
    return bool(os.environ.get("ARCADARR_LIBRARY_DIR", "").strip())


def source() -> str:
    """'env', 'wizard' or 'none': where the current library folder came from."""
    if settings.library_dir is None:
        return "none"
    return "env" if from_env() else "wizard"


def check(path: Path | None) -> dict:
    """Whether a folder exists and Arcadarr can write to it."""
    if path is None:
        return {"path": None, "exists": False, "writable": False}
    p = Path(path)
    exists = p.is_dir()
    return {
        "path": str(p),
        "exists": exists,
        "writable": exists and os.access(p, os.W_OK),
    }


def status() -> dict:
    out = check(settings.library_dir)
    out["source"] = source()
    return out


def apply_saved() -> None:
    """At start: use the wizard's folder when the environment sets none."""
    if settings.library_dir is not None or from_env():
        return
    from .. import runtime_config

    raw = runtime_config.get_with_fallback(LIBRARY_DIR_KEY, None)
    if not raw:
        return
    p = Path(str(raw)).expanduser()
    if p.is_dir():
        settings.library_dir = p


def save_from_wizard(raw: str | None) -> dict:
    """The wizard's folder. Saved and used at once when the environment sets
    no folder and the folder exists; otherwise only reported back."""
    if raw and not from_env():
        p = Path(raw).expanduser()
        if p.is_dir():
            from .. import runtime_config

            runtime_config.set_value(LIBRARY_DIR_KEY, str(p))
            settings.library_dir = p
    return status()
