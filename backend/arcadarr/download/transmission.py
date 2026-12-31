"""Transmission download client.

Transmission's RPC at ``/transmission/rpc`` enforces a CSRF token: a
``409 Conflict`` response carries the new token in the
``X-Transmission-Session-Id`` header. We retry once after the 409 with
the new token.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import DownloadJob

URL_KEY = "download_clients.transmission.url"
USER_KEY = "download_clients.transmission.username"
PASS_KEY = "download_clients.transmission.password"

# Transmission status enum:
#   0=stopped 1=check-wait 2=checking 3=download-wait
#   4=downloading 5=seed-wait 6=seeding
STATUS_LABEL = {
    0: "stopped",
    1: "check-wait",
    2: "checking",
    3: "download-wait",
    4: "downloading",
    5: "seed-wait",
    6: "seeding",
}


class TransmissionClient:
    name = "transmission"

    def __init__(
        self,
        base_url: str,
        username: str | None = None,
        password: str | None = None,
        *,
        timeout: float = 15.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self._timeout = timeout
        self._session_id: str | None = None
        self._client: httpx.Client | None = None

    @classmethod
    def from_config(cls) -> TransmissionClient | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        if not url:
            return None
        user = runtime_config.get_with_fallback(USER_KEY)
        pwd = runtime_config.get_with_fallback(PASS_KEY)
        return cls(
            base_url=str(url),
            username=str(user) if user else None,
            password=str(pwd) if pwd else None,
        )

    def _http(self) -> httpx.Client:
        if self._client is None:
            auth = (self.username, self.password) if self.username and self.password else None
            self._client = httpx.Client(
                timeout=self._timeout,
                follow_redirects=True,
                auth=auth,
            )
        return self._client

    def _rpc(self, method: str, args: dict | None = None) -> Any:
        body = {"method": method, "arguments": args or {}}
        headers = {"Content-Type": "application/json"}
        if self._session_id:
            headers["X-Transmission-Session-Id"] = self._session_id

        res = self._http().post(
            f"{self.base_url}/transmission/rpc",
            json=body,
            headers=headers,
        )
        if res.status_code == 409:
            self._session_id = res.headers.get("X-Transmission-Session-Id")
            headers["X-Transmission-Session-Id"] = self._session_id or ""
            res = self._http().post(
                f"{self.base_url}/transmission/rpc",
                json=body,
                headers=headers,
            )
        res.raise_for_status()
        data = outside_json.of(res) or {}
        if data.get("result") != "success":
            raise httpx.HTTPError(f"Transmission error: {data.get('result')!r}")
        return data.get("arguments", {})

    # ---------- public API ----------

    def test_connection(self) -> tuple[bool, str]:
        try:
            args = self._rpc("session-get")
            version = (args or {}).get("version", "?")
            return True, tr("Connected to Transmission {version}.", version=version)
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from Transmission.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        args = self._rpc(
            "torrent-add",
            {"filename": magnet_or_url, "labels": [category]},
        )
        added = args.get("torrent-added") or args.get("torrent-duplicate") or {}
        return added.get("hashString")

    def list(self) -> list[DownloadJob]:
        args = self._rpc(
            "torrent-get",
            {
                "fields": [
                    "id",
                    "hashString",
                    "name",
                    "percentDone",
                    "status",
                    "downloadDir",
                    "totalSize",
                    "haveValid",
                    "eta",
                    "labels",
                    "peersGettingFromUs",
                ],
            },
        )
        torrents = (args or {}).get("torrents", [])
        return [_to_job(t) for t in torrents if "arcadarr" in (t.get("labels") or [])]

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None:
        self._rpc(
            "torrent-remove",
            {"ids": [info_hash], "delete-local-data": delete_files},
        )

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None


def _to_job(t: dict) -> DownloadJob:
    return DownloadJob(
        info_hash=t.get("hashString"),
        name=t.get("name") or "",
        progress=float(t.get("percentDone") or 0.0),
        state=STATUS_LABEL.get(int(t.get("status") or 0), "unknown"),
        save_path=t.get("downloadDir"),
        size_bytes=int(t.get("totalSize") or 0) or None,
        downloaded_bytes=int(t.get("haveValid") or 0) or None,
        eta_seconds=int(t.get("eta") or 0) if t.get("eta", -1) >= 0 else None,
        seeders=t.get("peersGettingFromUs"),
    )
