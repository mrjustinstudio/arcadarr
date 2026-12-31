"""IGDB metadata provider — primary source.

IGDB v4 API. Auth is Twitch OAuth2 client_credentials grant. Tokens are
long-lived (~60 days) and cached via ``runtime_config`` so they survive
restarts. Tokens are re-minted on demand if a request fails 401.

Configuration keys (Setting table or env):
- ``metadata.igdb.client_id``
- ``metadata.igdb.client_secret``

The HTTP layer is intentionally a thin wrapper around ``httpx.Client``
so tests can monkeypatch ``IGDBProvider._post`` to return canned data.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import GameCandidate

log = logging.getLogger(__name__)

API_ROOT = "https://api.igdb.com/v4"
TOKEN_URL = "https://id.twitch.tv/oauth2/token"

CLIENT_ID_KEY = "metadata.igdb.client_id"
CLIENT_SECRET_KEY = "metadata.igdb.client_secret"
TOKEN_KEY = "metadata.igdb.token"
TOKEN_EXP_KEY = "metadata.igdb.token_expires_at"

PAGE = 500  # IGDB's largest page
GAP_SECONDS = 0.3  # between the requests of one reading: IGDB allows 4 a second
RETRY_WAITS = (2.0, 5.0, 15.0)  # after "too many requests" or a hiccup of IGDB's

# Arcadarr platform slug -> IGDB platform ids. A platform's own ``igdb_id``
# (if someone sets one) wins over this list.
IGDB_PLATFORMS: dict[str, tuple[int, ...]] = {
    "32x": (30,),
    "3do": (50,),
    "3ds": (37, 137),
    "a2600": (59,),
    "a5200": (66,),
    "a7800": (60,),
    "amiga": (16,),
    "appleii": (75,),
    "arcade": (52,),
    "atari800": (65,),
    "atarist": (63,),
    "c64": (15,),
    "coleco": (68,),
    "dos": (13,),
    "dreamcast": (23,),
    "famicom_fds": (51,),
    "gameandwatch": (307,),
    "gamecube": (21,),
    "gb": (33,),
    "gba": (24,),
    "gbc": (22,),
    "gg": (35,),
    "intellivision": (67,),
    "jaguar": (62,),
    "lynx": (61,),
    "md": (29,),
    "megacd": (78,),
    "msx": (27, 53),
    "n64": (4,),
    "nds": (20, 159),
    "neogeo": (80, 79),
    "neogeocd": (136,),
    "nes": (18, 99),
    "ngp": (119,),
    "ngpc": (120,),
    "odyssey2": (133,),
    "pcecd": (150,),
    "pcengine": (86,),
    "pcfx": (274,),
    "ps1": (7,),
    "ps2": (8,),
    "psp": (38,),
    "saturn": (32,),
    "scummvm": (13, 16),  # not Windows: its list is over 100,000 games
    "sg1000": (84,),
    "sms": (64,),
    "snes": (19, 58),
    "switch": (130,),
    "vboy": (87,),
    "vectrex": (70,),
    "wii": (5,),
    "wiiu": (41,),
    "ws": (57,),
    "wsc": (123,),
    "zx": (26,),
}
# The other way round. ScummVM shares DOS's and the Amiga's numbers.
IGDB_PLATFORM_MAP: dict[int, str] = {
    pid: slug for slug, ids in IGDB_PLATFORMS.items() if slug != "scummvm" for pid in ids
}
# A game that came out on several systems is shown as one of these if it can
# be, not as the C64 or DOS version of it.
_SHOWN_FIRST = {
    "nes", "snes", "n64", "gb", "gbc", "gba", "nds", "ps1", "ps2", "psp",
    "md", "saturn", "dreamcast", "a2600", "arcade",
}  # fmt: skip


class IGDBProvider:
    name = "igdb"

    def __init__(self, client_id: str, client_secret: str, *, timeout: float = 10.0):
        self.client_id = client_id
        self.client_secret = client_secret
        self._timeout = timeout

    # ---------- factory ----------

    @classmethod
    def from_config(cls) -> IGDBProvider | None:
        cid = runtime_config.get_with_fallback(CLIENT_ID_KEY)
        secret = runtime_config.get_with_fallback(CLIENT_SECRET_KEY)
        if not cid or not secret:
            return None
        return cls(client_id=str(cid), client_secret=str(secret))

    # ---------- auth ----------

    def _token(self, *, force_refresh: bool = False) -> str:
        if runtime_config.overriding_active():
            # A Test with typed credentials: the saved token says nothing
            # about them, and a token from unsaved ones mustn't be kept.
            token, _ = self._mint_token()
            return token
        if not force_refresh:
            cached = runtime_config.get_with_fallback(TOKEN_KEY)
            expires = runtime_config.get_with_fallback(TOKEN_EXP_KEY)
            if cached and expires:
                try:
                    if int(expires) - 60 > int(time.time()):
                        return str(cached)
                except (TypeError, ValueError):
                    pass
        token, expires_at = self._mint_token()
        runtime_config.set_value(TOKEN_KEY, token)
        runtime_config.set_value(TOKEN_EXP_KEY, expires_at)
        return token

    def _mint_token(self) -> tuple[str, int]:
        with httpx.Client(timeout=self._timeout) as h:
            # In the body, not the address: httpx logs every address.
            res = h.post(
                TOKEN_URL,
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "grant_type": "client_credentials",
                },
            )
            res.raise_for_status()
            data = outside_json.of(res)
        return data["access_token"], int(time.time()) + int(data.get("expires_in", 60 * 60 * 24 * 30))

    # ---------- HTTP ----------

    def _post(self, endpoint: str, body: str) -> list[dict[str, Any]]:
        token = self._token()
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(
                f"{API_ROOT}{endpoint}",
                headers={
                    "Client-ID": self.client_id,
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "text/plain",
                },
                content=body,
            )
            if res.status_code == 401:
                # token expired — refresh once and retry
                token = self._token(force_refresh=True)
                res = h.post(
                    f"{API_ROOT}{endpoint}",
                    headers={
                        "Client-ID": self.client_id,
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "text/plain",
                    },
                    content=body,
                )
            res.raise_for_status()
            return outside_json.of(res)

    def every(self, endpoint: str, fields: str, where: str) -> Iterator[list[dict[str, Any]]]:
        """Every row ``where`` finds, a page at a time, by id. Spaced out and
        tried again when IGDB is busy; other errors are raised."""
        last = 0
        while True:
            body = f"fields {fields}; where id > {last} & ({where}); sort id asc; limit {PAGE};"
            rows = self._patiently(endpoint, body)
            if rows:
                yield rows
            if len(rows) < PAGE:
                return
            last = max(r["id"] for r in rows)

    def _patiently(self, endpoint: str, body: str) -> list[dict[str, Any]]:
        for wait in (*RETRY_WAITS, None):
            time.sleep(GAP_SECONDS)
            try:
                return self._post(endpoint, body)
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                if wait is None or (code != 429 and code < 500):
                    raise
                why = f"HTTP {code}"
            except httpx.TransportError as e:
                if wait is None:
                    raise
                why = type(e).__name__
            log.info("IGDB: %s, waiting %.0f s before trying again", why, wait)
            time.sleep(wait)
        raise AssertionError("unreachable")

    # ---------- public API ----------

    _FIELDS = (
        "fields name,summary,first_release_date,cover.image_id,"
        "platforms,involved_companies.company.name,"
        "involved_companies.developer,involved_companies.publisher;"
    )

    def search(self, query: str, platform_slug: str | None = None) -> list[GameCandidate]:
        body = f'search "{_escape(query)}"; {self._FIELDS} limit 25;'
        rows = self._post("/games", body)
        return [c for c in (self._to_candidate(r, platform_slug) for r in rows) if c is not None]

    def fetch(self, provider_id: str) -> GameCandidate | None:
        try:
            iid = int(provider_id)
        except (TypeError, ValueError):
            return None
        body = f"where id = {iid}; {self._FIELDS} limit 1;"
        rows = self._post("/games", body)
        if not rows:
            return None
        return self._to_candidate(rows[0])

    def test_connection(self) -> tuple[bool, str]:
        try:
            self._post("/games", "fields name; limit 1;")
            return True, tr("Connected to IGDB.")
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from IGDB.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    # ---------- mapping ----------

    def _to_candidate(self, row: dict[str, Any], wanted: str | None = None) -> GameCandidate | None:
        if "name" not in row:
            return None
        platform_slug = _platform(row.get("platforms") or [], wanted)

        cover_url = None
        cover = row.get("cover") or {}
        if isinstance(cover, dict) and cover.get("image_id"):
            cover_url = f"https://images.igdb.com/igdb/image/upload/t_cover_big/{cover['image_id']}.jpg"

        developer = None
        publisher = None
        for ic in row.get("involved_companies", []) or []:
            company = (ic.get("company") or {}).get("name")
            if not company:
                continue
            if ic.get("developer") and not developer:
                developer = company
            if ic.get("publisher") and not publisher:
                publisher = company

        release_date = None
        ts = row.get("first_release_date")
        if isinstance(ts, int):
            release_date = time.strftime("%Y-%m-%d", time.gmtime(ts))

        return GameCandidate(
            provider=self.name,
            provider_id=str(row["id"]),
            title=row["name"],
            platform_slug=platform_slug,
            cover_url=cover_url,
            description=row.get("summary"),
            developer=developer,
            publisher=publisher,
            release_date=release_date,
            raw=row,
        )


def _platform(ids: list[int], wanted: str | None) -> str | None:
    """Which system to show a game as: the one asked for if it came out
    there, else one of the well-known ones, else the first we know."""
    ours = IGDB_PLATFORMS.get(wanted or "", ())
    if any(pid in ours for pid in ids):
        return wanted
    known = [IGDB_PLATFORM_MAP[pid] for pid in ids if pid in IGDB_PLATFORM_MAP]
    return next((slug for slug in known if slug in _SHOWN_FIRST), known[0] if known else None)


def _escape(value: str) -> str:
    return value.replace('"', '\\"')
