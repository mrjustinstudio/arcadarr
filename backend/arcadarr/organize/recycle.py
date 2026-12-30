"""Recycle bin, like Sonarr/Radarr's "Recycling Bin" setting.

When ``library.recycle_bin`` is set, a ROM that an upgrade replaces is moved
there instead of being left next to the new copy, under
``Arcadarr YYYY-MM-DD/<path inside the library>``, and a row is added to the
bin's ``_moves_log.csv`` (when,status,from,to,gb,files,reason). A .cue, .gdi
or .m3u takes the files it lists in the same folder with it. Arcadarr never
deletes anything from the recycle bin. With the setting empty, replaced files
stay where they are, as before.
"""

from __future__ import annotations

import csv
import logging
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from ..config import settings
from ..services import knobs

log = logging.getLogger(__name__)

SETTING_KEY = "library.recycle_bin"
LOG_NAME = "_moves_log.csv"
LOG_HEADER = ["when", "status", "from", "to", "gb", "files", "reason"]
SHEET_SUFFIXES = {".cue", ".gdi", ".m3u"}


def bin_path() -> Path | None:
    raw = knobs.get_str(SETTING_KEY).strip()
    return Path(raw) if raw else None


def sheet_members(sheet: Path) -> list[Path]:
    """Files a .cue / .gdi / .m3u lists that sit in its own folder."""
    try:
        text = sheet.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    names: list[str] = []
    suffix = sheet.suffix.lower()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if suffix == ".cue":
            m = re.match(r'(?i)FILE\s+"([^"]+)"', line) or re.match(r"(?i)FILE\s+(\S+)", line)
            if m:
                names.append(m.group(1))
        elif suffix == ".gdi":
            quoted = re.search(r'"([^"]+)"', line)
            parts = line.split()
            if quoted:
                names.append(quoted.group(1))
            elif len(parts) >= 5:
                names.append(parts[4])
        else:  # .m3u
            names.append(line)
    out: list[Path] = []
    for name in names:
        candidate = sheet.parent / Path(name.replace("\\", "/")).name
        if candidate.is_file() and candidate != sheet and candidate not in out:
            out.append(candidate)
    return out


def _relative(path: Path) -> Path:
    try:
        # The written path first: a system folder linked to another drive
        # keeps its place in the bin.
        return Path(os.path.abspath(path)).relative_to(os.path.abspath(settings.library_dir))
    except (ValueError, OSError, AttributeError, TypeError):
        pass
    try:
        return path.resolve().relative_to(Path(settings.library_dir).resolve())
    except (ValueError, OSError, AttributeError, TypeError):
        return Path(path.name)


def _free_name(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    n = 2
    while True:
        cand = dest.with_name(f"{stem} ({n}){suffix}")
        if not cand.exists():
            return cand
        n += 1


def _move(src: Path, dst: Path) -> None:
    """Rename when on the same filesystem; otherwise copy (contents and times,
    no permission change) and remove the original only after the copy worked."""
    try:
        os.rename(src, dst)
        return
    except OSError:
        pass
    shutil.copyfile(src, dst)
    st = src.stat()
    os.utime(dst, (st.st_atime, st.st_mtime))
    src.unlink()


def _log(root: Path, row: list) -> None:
    log_file = root / LOG_NAME
    new = not log_file.exists()
    with open(log_file, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(LOG_HEADER)
        w.writerow(row)


def recycle(path: Path | str, reason: str, *, keep: set[Path] | None = None) -> str:
    """Move a replaced ROM (and the files its sheet lists) to the recycle bin.

    Returns "recycled", "kept" (no recycle bin set: the file stays where it
    is) or "missing". Files in ``keep`` (e.g. the new copy) are never moved.
    Raises if a move fails, so the caller knows the file is still in place.
    """
    path = Path(path)
    if not path.is_file():
        return "missing"
    root = bin_path()
    if root is None:
        return "kept"
    keep = {p.resolve() for p in (keep or set())}
    files = [path]
    if path.suffix.lower() in SHEET_SUFFIXES:
        files += sheet_members(path)
    files = [f for f in files if f.resolve() not in keep]
    if not files:
        return "kept"
    day = root / f"Arcadarr {datetime.now():%Y-%m-%d}"
    total = 0
    moved: list[tuple[Path, Path]] = []
    try:
        for f in files:
            dest = _free_name(day / _relative(f))
            dest.parent.mkdir(parents=True, exist_ok=True)
            size = f.stat().st_size
            _move(f, dest)
            total += size
            moved.append((f, dest))
    except OSError:
        if moved:  # say what did move before the failure
            try:
                _log(
                    root,
                    [
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "partial",
                        str(path),
                        str(moved[0][1]),
                        f"{total / 1e9:.3f}",
                        len(moved),
                        f"Arcadarr: {reason}",
                    ],
                )
            except OSError:
                pass
        raise
    try:
        _log(
            root,
            [
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "moved",
                str(path),
                str(moved[0][1]),
                f"{total / 1e9:.3f}",
                len(moved),
                f"Arcadarr: {reason}",
            ],
        )
    except OSError as e:
        log.warning("recycle: moved %s but could not write the log: %s", path, e)
    log.info("recycle: %s -> %s (%s, %d file(s))", path, moved[0][1], reason, len(moved))
    return "recycled"


def remove(path: Path | str, reason: str) -> str:
    """Take a ROM out of the library on purpose (a copy reported as bad, with
    the admin's OK): to the recycle bin when one is set, else delete it, with
    the files its sheet lists. Returns "recycled", "deleted" or "missing".
    Raises if it fails, so the caller knows the file is still in place."""
    path = Path(path)
    if not path.is_file():
        return "missing"
    if bin_path() is not None:
        return recycle(path, reason)
    files = [path]
    if path.suffix.lower() in SHEET_SUFFIXES:
        files += sheet_members(path)
    for f in files:
        f.unlink(missing_ok=True)
    log.info("recycle: deleted %s (%s, %d file(s), no recycle bin set)", path, reason, len(files))
    return "deleted"
