"""A path someone typed (a form, the wizard, a setting), as a Path.

A NUL can't be in a path: on Linux, Path.resolve() and every file call
raise ValueError for one ("embedded null byte"), which was a 500 on
POST /api/import/scan. Here it is refused first, as NotAPath, which the app
answers with a 400 in these words wherever it's raised (main.py).
"""

from __future__ import annotations

from pathlib import Path

from .words import tr


class NotAPath(ValueError):
    """The text can't be a path."""


def typed(raw: object) -> Path:
    """``raw`` stripped, with ~ expanded, as a Path. NotAPath for a NUL."""
    text = str(raw if raw is not None else "").strip()
    if "\x00" in text:
        raise NotAPath(tr("A folder or file path can't have a NUL character in it."))
    # (Every caller is an admin-only route or the admin's own saved setting,
    # and each checks the folder after this: it's a path the admin chose.)
    # codeql[py/path-injection]
    return Path(text).expanduser()
