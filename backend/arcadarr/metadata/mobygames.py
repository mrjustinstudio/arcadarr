"""MobyGames metadata provider — tertiary source.

API v1 at https://api.mobygames.com/v1. Free key from
https://www.mobygames.com/info/api/. The free tier is rate-limited
(roughly 1 req/sec); we don't enforce that ourselves but the timeouts
+ small page sizes keep us under it during normal use.

Tests monkeypatch ``MobyGamesProvider._get``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import GameCandidate

API_ROOT = "https://api.mobygames.com/v1"

API_KEY_KEY = "metadata.mobygames.api_key"

# MobyGames platform id → our slug. MobyGames has 200+ platforms; we
# cover the consoles + handhelds we currently seed in the Platform
# table.
MG_PLATFORM_MAP: dict[int, str] = {
    22: "nes",
    15: "snes",
    9: "n64",
    10: "gb",
    57: "gbc",
    47: "gba",
    44: "nds",
    6: "ps1",
    7: "ps2",
    46: "psp",
    16: "md",
    23: "saturn",
    8: "dreamcast",
    28: "a2600",
    143: "arcade",
}


class MobyGamesProvider:
    name = "mobygames"

    def __init__(self, api_key: str, *, timeout: float = 10.0):
        self.api_key = api_key
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> MobyGamesProvider | None:
        key = runtime_config.get_with_fallback(API_KEY_KEY)
        if not key:
            return None
        return cls(api_key=str(key))

    # ---------- HTTP ----------

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        params = {**(params or {}), "api_key": self.api_key, "format": "normal"}
        with httpx.Client(timeout=self._timeout) as h:
            res = h.get(
                f"{API_ROOT}{path}",
                params=params,
                headers={"Accept": "application/json"},
            )
            res.raise_for_status()
            return outside_json.of(res)

    # ---------- public API ----------

    def search(self, query: str, platform_slug: str | None = None) -> list[GameCandidate]:
        params: dict[str, Any] = {"title": query, "limit": 25}
        if platform_slug:
            for mid, slug in MG_PLATFORM_MAP.items():
                if slug == platform_slug:
                    params["platform"] = mid
                    break
        body = self._get("/games", params)
        rows = (body or {}).get("games") or []
        return [c for c in (self._row_to_candidate(r) for r in rows) if c is not None]

    def fetch(self, provider_id: str) -> GameCandidate | None:
        try:
            iid = int(provider_id)
        except (TypeError, ValueError):
            return None
        body = self._get(f"/games/{iid}")
        if not isinstance(body, dict) or not body.get("title"):
            return None
        return self._row_to_candidate(body)

    def test_connection(self) -> tuple[bool, str]:
        try:
            self._get("/games", {"title": "mario", "limit": 1})
            return True, tr("Connected to MobyGames.")
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from MobyGames.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    # ---------- mapping ----------

    def _row_to_candidate(self, row: dict) -> GameCandidate | None:
        title = row.get("title")
        if not title:
            return None
        game_id = row.get("game_id") or row.get("id")

        # Pick first platform for which we have a mapping.
        platform_slug = None
        for entry in row.get("platforms") or []:
            pid = entry.get("platform_id")
            if pid and pid in MG_PLATFORM_MAP:
                platform_slug = MG_PLATFORM_MAP[pid]
                break

        cover_url = None
        sample_cover = row.get("sample_cover") or {}
        if sample_cover.get("image"):
            cover_url = sample_cover["image"]

        return GameCandidate(
            provider=self.name,
            provider_id=str(game_id) if game_id is not None else "",
            title=str(title),
            platform_slug=platform_slug,
            cover_url=cover_url,
            description=row.get("description"),
            raw=row,
        )
