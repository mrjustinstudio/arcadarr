"""Custom list: any URL that returns a JSON list of games.

The format is Arcadarr's own export (``{"games": [...]}``) or a bare
array, one object per game::

    [{"platform_slug": "snes", "title": "Chrono Trigger", "igdb_id": 1234}]

``platform`` works in place of ``platform_slug``. Platform slugs are
Arcadarr's (``snes``, ``n64``, ``ps1`` ...). A static file on a web
server, a GitHub gist's raw URL or a small script all work.

Settings: ``import_lists.custom.url`` and, optionally,
``import_lists.custom.auth_header`` (sent as the ``Authorization``
header, e.g. ``Bearer abc``).
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from ..words import tr
from .base import ImportListError, get_json, normalise_entries

URL_KEY = "import_lists.custom.url"
AUTH_KEY = "import_lists.custom.auth_header"

SETTINGS_KEYS: tuple[str, ...] = (URL_KEY, AUTH_KEY)
SECRET_SETTINGS: tuple[str, ...] = (AUTH_KEY,)


class CustomList:
    name = "custom"
    label = "Custom list (JSON URL)"

    def __init__(self, url: str, auth_header: str | None = None, timeout: float = 30.0):
        self.url = url
        self.auth_header = auth_header
        self.timeout = timeout

    @classmethod
    def from_config(cls) -> CustomList | None:
        url = str(runtime_config.get_with_fallback(URL_KEY) or "").strip()
        if not url:
            return None
        auth = str(runtime_config.get_with_fallback(AUTH_KEY) or "").strip() or None
        return cls(url, auth)

    def fetch(self) -> list[dict[str, Any]]:
        if not self.url.lower().startswith(("http://", "https://")):
            raise ImportListError(tr("The list URL must start with http:// or https://"))
        headers = {"Accept": "application/json"}
        if self.auth_header:
            headers["Authorization"] = self.auth_header
        with httpx.Client(timeout=self.timeout, follow_redirects=True) as h:
            return normalise_entries(get_json(h, self.url, headers=headers))
