"""ScreenScraper metadata provider — quaternary source.

API at https://api.screenscraper.fr/api2/. Auth pairs:
- developer creds (devid + devpassword) — required, register at the
  ScreenScraper forum
- user creds (ssid + sspassword) — optional, raises rate limits

Endpoints used:
- ``jeuRecherche.php``   game search by name
- ``jeuInfos.php``        game lookup by ID
- ``ssuserInfos.php``     used by test_connection

ScreenScraper is the canonical source for arcade / MAME metadata, so
the metadata chain promotes it to first when ``platform_slug == arcade``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import __version__, outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import GameCandidate

API_ROOT = "https://api.screenscraper.fr/api2"
SOFTWARE = "Arcadarr"
SOFTWARE_VERSION = __version__

DEV_ID_KEY = "metadata.screenscraper.dev_id"
DEV_PASSWORD_KEY = "metadata.screenscraper.dev_password"
USER_KEY = "metadata.screenscraper.user"
USER_PASSWORD_KEY = "metadata.screenscraper.password"

# ScreenScraper system id → our slug.
SS_PLATFORM_MAP: dict[int, str] = {
    3: "nes",
    4: "snes",
    14: "n64",
    9: "gb",
    10: "gbc",
    12: "gba",
    15: "nds",
    57: "ps1",
    58: "ps2",
    61: "psp",
    1: "md",
    22: "saturn",
    23: "dreamcast",
    26: "a2600",
    75: "arcade",
}


class ScreenScraperProvider:
    name = "screenscraper"

    def __init__(
        self,
        dev_id: str,
        dev_password: str,
        user: str | None = None,
        user_password: str | None = None,
        *,
        timeout: float = 12.0,
    ):
        self.dev_id = dev_id
        self.dev_password = dev_password
        self.user = user
        self.user_password = user_password
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> ScreenScraperProvider | None:
        dev_id = runtime_config.get_with_fallback(DEV_ID_KEY)
        dev_pw = runtime_config.get_with_fallback(DEV_PASSWORD_KEY)
        if not dev_id or not dev_pw:
            return None
        user = runtime_config.get_with_fallback(USER_KEY)
        user_pw = runtime_config.get_with_fallback(USER_PASSWORD_KEY)
        return cls(
            dev_id=str(dev_id),
            dev_password=str(dev_pw),
            user=str(user) if user else None,
            user_password=str(user_pw) if user_pw else None,
        )

    # ---------- HTTP ----------

    def _params(self, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        p: dict[str, Any] = {
            "devid": self.dev_id,
            "devpassword": self.dev_password,
            "softname": SOFTWARE,
            "output": "json",
        }
        if self.user and self.user_password:
            p["ssid"] = self.user
            p["sspassword"] = self.user_password
        if extra:
            p.update(extra)
        return p

    def _get(self, endpoint: str, params: dict[str, Any]) -> Any:
        with httpx.Client(timeout=self._timeout) as h:
            res = h.get(f"{API_ROOT}/{endpoint}", params=self._params(params))
            res.raise_for_status()
            return outside_json.of(res)

    # ---------- public API ----------

    def search(self, query: str, platform_slug: str | None = None) -> list[GameCandidate]:
        params: dict[str, Any] = {"recherche": query}
        if platform_slug:
            for sid, slug in SS_PLATFORM_MAP.items():
                if slug == platform_slug:
                    params["systemeid"] = sid
                    break
        body = self._get("jeuRecherche.php", params)
        rows = (((body or {}).get("response") or {}).get("jeux")) or []
        return [c for c in (self._row_to_candidate(r) for r in rows) if c is not None]

    def fetch(self, provider_id: str) -> GameCandidate | None:
        try:
            iid = int(provider_id)
        except (TypeError, ValueError):
            return None
        body = self._get("jeuInfos.php", {"gameid": iid})
        row = ((body or {}).get("response") or {}).get("jeu")
        if not row:
            return None
        return self._row_to_candidate(row)

    def test_connection(self) -> tuple[bool, str]:
        try:
            self._get("ssuserInfos.php", {})
            return True, tr("Connected to ScreenScraper.")
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from ScreenScraper.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    # ---------- mapping ----------

    def _pick_text(self, entries: Any, fallback_lang: str = "en") -> str | None:
        """ScreenScraper returns localized text as a list of
        ``{langue, text}`` dicts — pick the English entry, falling
        back to the first one."""
        if not isinstance(entries, list):
            return None
        en = next((e.get("text") for e in entries if e.get("langue") == fallback_lang), None)
        if en:
            return en
        for e in entries:
            text = e.get("text")
            if text:
                return text
        return None

    def _row_to_candidate(self, row: dict) -> GameCandidate | None:
        title = self._pick_text(row.get("noms")) or row.get("nom")
        if not title:
            return None

        game_id = row.get("id")
        systeme = row.get("systeme") or {}
        sid = systeme.get("id")
        platform_slug = SS_PLATFORM_MAP.get(int(sid)) if sid else None

        cover_url = None
        for media in row.get("medias") or []:
            if media.get("type") in {"box-2D", "box-3D"} and media.get("url"):
                cover_url = media["url"]
                break

        description = self._pick_text(row.get("synopsis"))

        publisher = (row.get("editeur") or {}).get("text")
        developer = (row.get("developpeur") or {}).get("text")

        release_date = None
        for date_entry in row.get("dates") or []:
            if date_entry.get("region") == "us":
                release_date = date_entry.get("text")
                break
        if not release_date and row.get("dates"):
            release_date = row["dates"][0].get("text")

        return GameCandidate(
            provider=self.name,
            provider_id=str(game_id) if game_id is not None else "",
            title=str(title),
            platform_slug=platform_slug,
            cover_url=cover_url,
            description=description,
            developer=developer,
            publisher=publisher,
            release_date=release_date,
            raw=row,
        )
