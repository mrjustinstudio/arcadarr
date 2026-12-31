"""Flood download client (Flood's REST API).

Flood is a web front-end for rTorrent, qBittorrent or Transmission with its
own API. Sign in with ``POST /api/auth/authenticate`` (a cookie comes back),
add with ``/api/torrents/add-urls`` or ``/api/torrents/add-files``, list
with ``GET /api/torrents`` and remove with ``/api/torrents/delete``.

Torrents get the tag ``arcadarr`` and only those are listed. A .torrent
link is downloaded here, as for qBittorrent, so the info hash is known.

Self-contained: settings keys, HTTP and parsing all live here. Tests
monkeypatch ``FloodClient._request``.
"""

from __future__ import annotations

import base64
from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import DownloadJob
from .qbittorrent import DownloadRefused, _info_hash_from_magnet, fetch_torrent
from .torrentfile import torrent_info_hash

URL_KEY = "download_clients.flood.url"
USER_KEY = "download_clients.flood.username"
PASS_KEY = "download_clients.flood.password"
DIR_KEY = "download_clients.flood.destination"

SETTINGS_KEYS = (URL_KEY, USER_KEY, PASS_KEY, DIR_KEY)
SECRET_SETTINGS = (PASS_KEY,)

TAG = "arcadarr"


class FloodClient:
    name = "flood"

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        destination: str = "",
        *,
        timeout: float = 20.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.destination = destination
        self._timeout = timeout
        self._http: httpx.Client | None = None

    @classmethod
    def from_config(cls) -> FloodClient | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        user = runtime_config.get_with_fallback(USER_KEY)
        if not url or not user:
            return None
        return cls(
            base_url=str(url),
            username=str(user),
            password=str(runtime_config.get_with_fallback(PASS_KEY) or ""),
            destination=str(runtime_config.get_with_fallback(DIR_KEY) or ""),
        )

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(base_url=self.base_url, timeout=self._timeout)
            res = self._http.post(
                "/api/auth/authenticate",
                json={"username": self.username, "password": self.password},
            )
            if res.status_code == 401:
                self._http = None
                raise httpx.HTTPError("Flood refused the user name or password.")
            res.raise_for_status()
        return self._http

    def _request(self, method: str, path: str, *, json: Any = None) -> Any:
        res = self._client().request(method, path, json=json)
        if res.status_code == 401:  # session cookie expired: sign in again, once
            self._http = None
            res = self._client().request(method, path, json=json)
        res.raise_for_status()
        return outside_json.of(res) if res.content else None

    # ---------- public API ----------

    def test_connection(self) -> tuple[bool, str]:
        try:
            status = self._request("GET", "/api/client/connection-test") or {}
            if status.get("isConnected") is False:
                return False, tr("Signed in to Flood, but Flood can't reach its torrent client.")
            return True, tr("Connected to Flood.")
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from Flood.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, str(e) if "Flood" in str(e) else tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    def _options(self) -> dict:
        opts: dict[str, Any] = {"tags": [TAG], "start": True}
        if self.destination:
            opts["destination"] = self.destination
        return opts

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        if magnet_or_url.lower().startswith(("http://", "https://")):
            kind, payload = fetch_torrent(magnet_or_url)
            if kind == "torrent":
                data = bytes(payload)
                files = [base64.b64encode(data).decode("ascii")]
                self._request("POST", "/api/torrents/add-files", json={"files": files, **self._options()})
                return torrent_info_hash(data)
            magnet_or_url = str(payload)
        info_hash = _info_hash_from_magnet(magnet_or_url)
        if info_hash is None:
            raise DownloadRefused("Not a magnet link or torrent download")
        self._request("POST", "/api/torrents/add-urls", json={"urls": [magnet_or_url], **self._options()})
        return info_hash

    def list(self) -> list[DownloadJob]:
        data = self._request("GET", "/api/torrents") or {}
        out: list[DownloadJob] = []
        for t in (data.get("torrents") or {}).values():
            if TAG not in (t.get("tags") or []):
                continue
            out.append(_torrent_to_job(t))
        return out

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None:
        self._request(
            "POST",
            "/api/torrents/delete",
            json={"hashes": [info_hash.upper()], "deleteData": bool(delete_files)},
        )


def _torrent_to_job(t: dict) -> DownloadJob:
    status = {s.lower() for s in t.get("status") or []}
    pct = float(t.get("percentComplete") or 0.0)
    if "error" in status:
        state = "error"
    elif "checking" in status:
        state = "checking"
    elif "seeding" in status:
        state = "seeding"
    elif "complete" in status or pct >= 100:
        state = "completed"
    elif "stopped" in status:
        state = "stopped"
    else:
        state = "downloading"
    eta = t.get("eta")
    return DownloadJob(
        info_hash=str(t.get("hash") or "").lower() or None,
        name=t.get("name") or "",
        progress=min(pct / 100.0, 1.0),
        state=state,
        save_path=t.get("directory") or None,
        size_bytes=int(t.get("sizeBytes") or 0) or None,
        downloaded_bytes=int(t.get("bytesDone") or 0) or None,
        eta_seconds=int(eta) if isinstance(eta, (int, float)) and eta >= 0 else None,
        seeders=t.get("seedsConnected") if isinstance(t.get("seedsConnected"), int) else None,
    )
