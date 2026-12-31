"""TheGamesDB metadata provider — secondary source.

API v1 at https://api.thegamesdb.net/v1. Free key registers in ~30s
at https://thegamesdb.net/. We POST to /Games/ByGameName for search
and /Games/ByGameID for fetch; cover art lives in `boxart` and is
fetched separately via /Games/Images.

Tests monkeypatch ``TheGamesDBProvider._get`` so no network calls
fire during the suite.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import GameCandidate

API_ROOT = "https://api.thegamesdb.net/v1"
COVER_BASE = "https://cdn.thegamesdb.net/images/medium/boxart/front/"

API_KEY_KEY = "metadata.thegamesdb.api_key"

# TheGamesDB platform id → our slug. Hand-curated; many more exist.
TGDB_PLATFORM_MAP: dict[int, str] = {
    7: "nes",
    6: "snes",
    3: "n64",
    4: "gb",
    41: "gbc",
    5: "gba",
    8: "nds",
    10: "ps1",
    11: "ps2",
    13: "psp",
    36: "md",
    17: "saturn",
    16: "dreamcast",
    22: "a2600",
    23: "arcade",
}


class TheGamesDBProvider:
    name = "thegamesdb"

    def __init__(self, api_key: str, *, timeout: float = 10.0):
        self.api_key = api_key
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> TheGamesDBProvider | None:
        key = runtime_config.get_with_fallback(API_KEY_KEY)
        if not key:
            return None
        return cls(api_key=str(key))

    # ---------- HTTP ----------

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        params = {**(params or {}), "apikey": self.api_key}
        with httpx.Client(timeout=self._timeout) as h:
            res = h.get(f"{API_ROOT}{path}", params=params)
            res.raise_for_status()
            return outside_json.of(res)

    # ---------- public API ----------

    def search(self, query: str, platform_slug: str | None = None) -> list[GameCandidate]:
        params: dict[str, Any] = {
            "name": query,
            "fields": ",".join(
                [
                    "players",
                    "publishers",
                    "developers",
                    "genres",
                    "overview",
                    "rating",
                    "platform",
                    "coop",
                    "youtube",
                    "os",
                    "processor",
                    "ram",
                    "hdd",
                    "video",
                    "sound",
                    "alternates",
                ]
            ),
            "include": "boxart",
        }
        body = self._get("/Games/ByGameName", params)
        return self._extract_candidates(body)

    def fetch(self, provider_id: str) -> GameCandidate | None:
        try:
            iid = int(provider_id)
        except (TypeError, ValueError):
            return None
        body = self._get(
            "/Games/ByGameID",
            {"id": iid, "fields": "publishers,developers,overview,platform", "include": "boxart"},
        )
        candidates = self._extract_candidates(body)
        return candidates[0] if candidates else None

    def test_connection(self) -> tuple[bool, str]:
        try:
            self._get("/Games/ByGameName", {"name": "mario"})
            return True, tr("Connected to TheGamesDB.")
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from TheGamesDB.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    # ---------- mapping ----------

    def _extract_candidates(self, body: dict | None) -> list[GameCandidate]:
        if not isinstance(body, dict):
            return []
        data = body.get("data") or {}
        rows = data.get("games") or []
        included = body.get("include") or {}
        boxart = (included.get("boxart") or {}).get("data") or {}

        out: list[GameCandidate] = []
        for row in rows:
            candidate = self._row_to_candidate(row, boxart)
            if candidate is not None:
                out.append(candidate)
        return out

    def _row_to_candidate(self, row: dict, boxart: dict) -> GameCandidate | None:
        title = row.get("game_title") or row.get("title")
        if not title:
            return None
        platform_id = row.get("platform")
        platform_slug = TGDB_PLATFORM_MAP.get(int(platform_id)) if platform_id else None

        cover_url = None
        game_id = row.get("id")
        if game_id is not None:
            entries = boxart.get(str(game_id)) or []
            for entry in entries:
                if entry.get("side") == "front" and entry.get("filename"):
                    cover_url = f"{COVER_BASE}{entry['filename']}"
                    break

        release_date = row.get("release_date")
        return GameCandidate(
            provider=self.name,
            provider_id=str(game_id) if game_id is not None else "",
            title=str(title),
            platform_slug=platform_slug,
            cover_url=cover_url,
            description=row.get("overview"),
            release_date=str(release_date) if release_date else None,
            raw=row,
        )
