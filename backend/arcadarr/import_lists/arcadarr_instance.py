"""Another Arcadarr: add the games another instance has.

Reads ``GET <url>/api/lists/export`` on the other instance with its API
key (Settings > Security there). By default only the games it monitors
come across; a platform filter narrows it further.

Settings: ``import_lists.arcadarr.url``, ``import_lists.arcadarr.api_key``
(secret), ``import_lists.arcadarr.monitored_only`` (default true) and
``import_lists.arcadarr.platforms`` (comma-separated slugs, optional).
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import runtime_config
from ..words import tr
from .base import ImportListError, get_json, normalise_entries

URL_KEY = "import_lists.arcadarr.url"
API_KEY_KEY = "import_lists.arcadarr.api_key"
MONITORED_ONLY_KEY = "import_lists.arcadarr.monitored_only"
PLATFORMS_KEY = "import_lists.arcadarr.platforms"

SETTINGS_KEYS: tuple[str, ...] = (URL_KEY, API_KEY_KEY, MONITORED_ONLY_KEY, PLATFORMS_KEY)
SECRET_SETTINGS: tuple[str, ...] = (API_KEY_KEY,)


def _truthy(value, default: bool) -> bool:
    if value is None or str(value).strip() == "":
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


class ArcadarrList:
    name = "arcadarr"
    label = "Another Arcadarr"

    def __init__(
        self,
        url: str,
        api_key: str,
        monitored_only: bool = True,
        platforms: set[str] | None = None,
        timeout: float = 30.0,
    ):
        self.url = url.rstrip("/")
        self.api_key = api_key
        self.monitored_only = monitored_only
        self.platforms = platforms or set()
        self.timeout = timeout

    @classmethod
    def from_config(cls) -> ArcadarrList | None:
        url = str(runtime_config.get_with_fallback(URL_KEY) or "").strip()
        key = str(runtime_config.get_with_fallback(API_KEY_KEY) or "").strip()
        if not url or not key:
            return None
        raw_platforms = str(runtime_config.get_with_fallback(PLATFORMS_KEY) or "")
        platforms = {p.strip().lower() for p in raw_platforms.split(",") if p.strip()}
        return cls(
            url,
            key,
            monitored_only=_truthy(runtime_config.get_with_fallback(MONITORED_ONLY_KEY), True),
            platforms=platforms,
        )

    def fetch(self) -> list[dict[str, Any]]:
        if not self.url.lower().startswith(("http://", "https://")):
            raise ImportListError(tr("The Arcadarr URL must start with http:// or https://"))
        params = {"fmt": "json", "monitored_only": "true" if self.monitored_only else "false"}
        headers = {"X-Api-Key": self.api_key, "Accept": "application/json"}
        with httpx.Client(timeout=self.timeout) as h:
            data = get_json(h, f"{self.url}/api/lists/export", params=params, headers=headers)
        if not isinstance(data, dict) or "games" not in data:
            raise ImportListError(tr("That URL didn't answer like Arcadarr (no games list)"))
        entries = normalise_entries(data)
        if self.platforms:
            entries = [e for e in entries if e["platform_slug"] in self.platforms]
        return entries
