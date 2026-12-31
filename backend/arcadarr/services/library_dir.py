"""Where the ROM library lives.

``ARCADARR_LIBRARY_DIR`` sets it; the Docker image sets it to ``/library``.
A bare-metal install without the variable can pick the folder in the setup
wizard instead: the wizard saves it as ``library.dir`` and it's applied at
start. The environment variable always wins over the saved folder.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from .. import typed_path
from ..config import settings
from ..words import tr

log = logging.getLogger(__name__)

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


ORGANIZE_KEY = "library.organize"


ORGANIZE_ENV = "ARCADARR_LIBRARY_ORGANIZE"
_TRUE = ("1", "true", "yes", "on")
_FALSE = ("0", "false", "no", "off")


def organize_from_env() -> bool | None:
    """ARCADARR_LIBRARY_ORGANIZE as a bool, or None when unset (or not a
    true/false word, which is logged and ignored)."""
    from ..config import settings

    raw = settings.library_organize
    if raw is None or str(raw).strip() == "":
        return None
    word = str(raw).strip().lower()
    if word in _TRUE:
        return True
    if word in _FALSE:
        return False
    log.warning("%s=%r isn't true or false; using the setting instead", ORGANIZE_ENV, raw)
    return None


def organizes() -> bool:
    """Does Arcadarr file imports into the library folder? On by default.
    Off is an in-place library: ROMs stay where they land and the library
    folder is only read (it may be mounted read-only).
    ARCADARR_LIBRARY_ORGANIZE, when set, wins over the setting."""
    from .. import runtime_config

    env = organize_from_env()
    if env is not None:
        return env
    raw = runtime_config.get_with_fallback(ORGANIZE_KEY, None)
    if raw is None or str(raw).strip() == "":
        return True
    return str(raw).strip().lower() not in ("0", "false", "no", "off")


def health() -> dict:
    """The library's health check. A library Arcadarr can't write to is
    fine when it doesn't organize into it (an in-place library, often
    mounted read-only on purpose); otherwise imports would fail, so it's a
    failure. No library folder at all is fine: files stay where they land."""
    st = status()
    org = organizes()
    out = dict(st)
    out["organize"] = org
    if st["path"] is None:
        out.update(ok=True, message=tr("No library folder: imported files stay where they land."))
    elif not st["exists"]:
        out.update(ok=False, message=tr("The library folder {path} doesn't exist.", path=st["path"]))
    elif st["writable"]:
        out.update(ok=True, message=tr("Writable."))
    elif not org:
        out.update(ok=True, read_only=True, message=tr("Read-only (in-place library)."))
    else:
        out.update(
            ok=False,
            message=(
                tr(
                    "Arcadarr can't write to {path}, so imports can't be filed there. "
                    "Mount it read-write (in Docker, without :ro) and check its permissions (PUID/PGID), "
                    "or turn off Settings > Maintenance > Library > File imports into the library "
                    "(or set ARCADARR_LIBRARY_ORGANIZE=false).",
                    path=st["path"],
                )
            ),
        )
    return out


def apply_saved() -> None:
    """At start: use the wizard's folder when the environment sets none."""
    if settings.library_dir is not None or from_env():
        return
    from .. import runtime_config

    raw = runtime_config.get_with_fallback(LIBRARY_DIR_KEY, None)
    if not raw:
        return
    try:
        p = typed_path.typed(raw)
    except typed_path.NotAPath:
        return  # a saved value that can't be a path: as if none were saved
    if p.is_dir():
        settings.library_dir = p


def save_from_wizard(raw: str | None) -> dict:
    """The wizard's folder. Saved and used at once when the environment sets
    no folder and the folder exists; otherwise only reported back."""
    if raw and not from_env():
        # (Admin only (the setup wizard): the admin picks the library folder, which
        # can be anywhere on the disk. Only checked to be a folder here.)
        # codeql[py/path-injection]
        p = typed_path.typed(raw)
        # (The same folder, checked to be one.)
        # codeql[py/path-injection]
        if p.is_dir():
            from .. import runtime_config

            runtime_config.set_value(LIBRARY_DIR_KEY, str(p))
            settings.library_dir = p
    return status()
