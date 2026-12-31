"""Deluge download client (Deluge Web JSON-RPC).

The Deluge Web UI exposes a JSON-RPC at ``/json``. Auth is ``auth.login``
which sets a session cookie. ``core.add_torrent_magnet`` is the canonical
add for magnets; for ``.torrent`` URLs, ``core.add_torrent_url`` is the
right call.
"""

from __future__ import annotations

import itertools
from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import DownloadJob

URL_KEY = "download_clients.deluge.url"
PASS_KEY = "download_clients.deluge.password"

DELUGE_FIELDS = [
    "name",
    "hash",
    "progress",
    "state",
    "save_path",
    "total_size",
    "all_time_download",
    "eta",
    "num_seeds",
    "label",
]


class DelugeClient:
    name = "deluge"

    def __init__(self, base_url: str, password: str, *, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.password = password
        self._timeout = timeout
        self._client: httpx.Client | None = None
        self._counter = itertools.count(1)
        self._authed = False

    @classmethod
    def from_config(cls) -> DelugeClient | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        pwd = runtime_config.get_with_fallback(PASS_KEY) or ""
        if not url:
            return None
        return cls(base_url=str(url), password=str(pwd))

    # ---------- HTTP ----------

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=self._timeout, follow_redirects=True)
        return self._client

    def _rpc(self, method: str, params: list | None = None) -> Any:
        if not self._authed and method != "auth.login":
            self._login()
        body = {
            "id": next(self._counter),
            "method": method,
            "params": params or [],
        }
        res = self._http().post(
            f"{self.base_url}/json",
            json=body,
            headers={"Content-Type": "application/json"},
        )
        res.raise_for_status()
        data = outside_json.of(res) or {}
        if data.get("error"):
            raise httpx.HTTPError(f"Deluge RPC error: {data['error']}")
        return data.get("result")

    def _login(self) -> None:
        ok = self._rpc("auth.login", [self.password])
        if not ok:
            raise httpx.HTTPError("Deluge login refused.")
        self._authed = True

    # ---------- public API ----------

    def test_connection(self) -> tuple[bool, str]:
        try:
            self._login()
            version = self._rpc("daemon.info") or "?"
            return True, tr("Connected to Deluge {version}.", version=version)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        if magnet_or_url.startswith("magnet:"):
            torrent_id = self._rpc("core.add_torrent_magnet", [magnet_or_url, {}])
        else:
            torrent_id = self._rpc("core.add_torrent_url", [magnet_or_url, {}])
        if torrent_id and category:
            try:
                self._rpc("label.set_torrent", [torrent_id, category])
            except Exception:
                # Label plugin not enabled — proceed without categorisation.
                pass
        return torrent_id

    def list(self) -> list[DownloadJob]:
        result = (
            self._rpc(
                "core.get_torrents_status",
                [{"label": "arcadarr"}, DELUGE_FIELDS],
            )
            or {}
        )
        return [_to_job(thash, row) for thash, row in result.items()]

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None:
        self._rpc("core.remove_torrent", [info_hash, delete_files])

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
            self._authed = False


def _to_job(thash: str, row: dict) -> DownloadJob:
    progress = float(row.get("progress") or 0.0) / 100.0
    return DownloadJob(
        info_hash=thash,
        name=row.get("name") or "",
        progress=progress,
        state=str(row.get("state") or "").lower(),
        save_path=row.get("save_path"),
        size_bytes=int(row.get("total_size") or 0) or None,
        downloaded_bytes=int(row.get("all_time_download") or 0) or None,
        eta_seconds=int(row.get("eta") or 0) or None,
        seeders=row.get("num_seeds"),
    )
