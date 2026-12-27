"""Remote path mappings, the way Sonarr and Radarr do them.

When the download client runs on another machine (a seedbox, or a NAS
container with different mount points), the paths it reports are not paths
on the machine Arcadarr runs on. Each mapping says "where the client says
<remote>, look at <local> here".

Stored in the ``download_clients.remote_path_mappings`` setting as
``remote=local`` pairs, one per line (``;`` also separates pairs). The most
specific (longest) remote prefix wins. Paths that match no mapping are used
as the client reported them.
"""

from __future__ import annotations

import re
from pathlib import Path

from .. import runtime_config

SETTING_KEY = "download_clients.remote_path_mappings"


def parse(text: str | None) -> list[tuple[str, str]]:
    """``"remote=local"`` pairs from the setting text, longest remote first."""
    pairs: list[tuple[str, str]] = []
    for chunk in re.split(r"[;\n]", text or ""):
        if "=" not in chunk:
            continue
        remote, local = (part.strip() for part in chunk.split("=", 1))
        if remote and local:
            pairs.append((remote, local))
    pairs.sort(key=lambda pair: len(pair[0]), reverse=True)
    return pairs


def configured() -> list[tuple[str, str]]:
    """The mappings saved in Settings (empty when none are set)."""
    return parse(runtime_config.get_with_fallback(SETTING_KEY, ""))


def to_local(path: str, pairs: list[tuple[str, str]] | None = None) -> str:
    """Translate a path the download client reported into a local path."""
    if pairs is None:
        pairs = configured()
    norm = path.replace("\\", "/")
    for remote, local in pairs:
        prefix = remote.replace("\\", "/").rstrip("/")
        if not prefix:
            continue
        if norm == prefix or norm.startswith(prefix + "/"):
            rest = norm[len(prefix) :].lstrip("/")
            return str(Path(local) / rest) if rest else local
    return path
