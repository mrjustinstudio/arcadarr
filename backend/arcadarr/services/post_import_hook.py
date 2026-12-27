"""Post-import "trigger file" hook for tools that watch a path.

Steam ROM Manager, EmuDeck's parsers, and various ES-DE add-ons re-scan
their library when a watched file changes. This module touches a
configured file after each successful import so those tools pick up
new ROMs without manual intervention.

The file's *contents* are a tiny JSON record of the most recent
import — useful for debugging, but the watchers don't need to parse
it; the mtime change alone triggers them.

Operator config:

- ``post_import.trigger_file_path`` — absolute path to write to.
  Empty / unset disables the hook entirely.

The path is resolved relative to ``ARCADARR_DATA_DIR`` if not absolute,
so a Docker bind-mount can expose it back to the host without leaking
the container's filesystem layout.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from .. import runtime_config
from ..config import settings

TRIGGER_PATH_KEY = "post_import.trigger_file_path"


def write(*, game_title: str, platform_slug: str, file_path: str) -> dict:
    """Write the trigger file. No-op when not configured. Returns a
    summary dict suitable for logging."""
    raw = runtime_config.get_with_fallback(TRIGGER_PATH_KEY)
    if not raw:
        return {"skipped": True, "reason": "not configured"}

    target = Path(str(raw))
    if not target.is_absolute():
        target = settings.data_dir / target

    payload = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "title": game_title,
        "platform": platform_slug,
        "file": file_path,
    }

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload) + "\n", encoding="utf-8")
        return {"ok": True, "path": str(target)}
    except OSError as e:
        # Never let a bad config block import. Surface the error in the
        # returned dict so the caller can include it in its summary.
        return {"ok": False, "error": str(e), "path": str(target)}
