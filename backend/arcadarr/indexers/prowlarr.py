"""Prowlarr indexer integration.

Prowlarr aggregates many indexers behind one Newznab-shaped HTTP
surface; we configure a URL + API key and query everything in one
call. Tests monkeypatch ``ProwlarrIndexer._get`` to return canned
JSON without hitting the network.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr

URL_KEY = "indexers.prowlarr.url"
KEY_KEY = "indexers.prowlarr.api_key"


@dataclass
class Release:
    indexer: str
    title: str
    download_url: str
    info_hash: str | None
    size_bytes: int
    seeders: int | None
    publish_date: str | None
    categories: list[int]
    raw: dict[str, Any] | None = None


class ProwlarrIndexer:
    name = "prowlarr"

    def __init__(self, base_url: str, api_key: str, *, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> ProwlarrIndexer | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        key = runtime_config.get_with_fallback(KEY_KEY)
        if not url or not key:
            return None
        return cls(base_url=str(url), api_key=str(key))

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        with httpx.Client(timeout=self._timeout) as h:
            res = h.get(
                f"{self.base_url}{path}",
                headers={"X-Api-Key": self.api_key, "Accept": "application/json"},
                params=params or {},
            )
            res.raise_for_status()
            return outside_json.of(res)

    def test_connection(self) -> tuple[bool, str]:
        try:
            data = self._get("/api/v1/system/status")
            version = (data or {}).get("version", "?")
            return True, tr("Connected to Prowlarr {version}.", version=version)
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from Prowlarr.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    def search(
        self,
        query: str,
        categories: list[int] | None = None,
        *,
        indexer_ids: list[int] | None = None,
        limit: int = 100,
    ) -> list[Release]:
        params: dict[str, Any] = {
            "query": query,
            "type": "search",
            "limit": limit,
        }
        if categories:
            params["categories"] = ",".join(str(c) for c in categories)
        if indexer_ids:
            params["indexerIds"] = ",".join(str(i) for i in indexer_ids)

        rows = self._get("/api/v1/search", params=params) or []
        return [_to_release(r) for r in rows if isinstance(r, dict)]


def _to_release(row: dict[str, Any]) -> Release:
    cats: list[int] = []
    for c in row.get("categories", []) or []:
        if isinstance(c, dict) and isinstance(c.get("id"), int):
            cats.append(c["id"])
        elif isinstance(c, int):
            cats.append(c)

    info_hash = row.get("infoHash") or row.get("info_hash")
    download_url = row.get("downloadUrl") or row.get("magnetUrl") or row.get("link") or ""

    return Release(
        indexer=row.get("indexer") or row.get("indexerName") or "prowlarr",
        title=row.get("title") or "",
        download_url=download_url,
        info_hash=info_hash,
        size_bytes=int(row.get("size") or 0),
        seeders=row.get("seeders"),
        publish_date=row.get("publishDate"),
        categories=cats,
        raw=row,
    )
