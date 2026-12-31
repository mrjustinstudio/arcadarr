"""Aria2 download client (JSON-RPC).

aria2 answers JSON-RPC at ``<url>/jsonrpc`` when started with
``--enable-rpc``; the ``--rpc-secret`` goes first in every call as
``token:<secret>``. ``aria2.addUri`` takes a magnet or link,
``aria2.addTorrent`` a base64 .torrent; both return a gid.

The download's id is its BitTorrent info hash (known from the magnet or
file, and reported by ``tellStatus``), so it survives aria2 swapping a
magnet's metadata task for the real download. Plain HTTP downloads have no
hash and use their gid. aria2 can't delete a download's files over RPC, so
``remove`` leaves them.

Self-contained: settings keys, HTTP and parsing all live here. Tests
monkeypatch ``Aria2Client._call``.
"""

from __future__ import annotations

import base64
import posixpath
from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import DownloadJob
from .qbittorrent import _info_hash_from_magnet, fetch_torrent
from .torrentfile import torrent_info_hash

URL_KEY = "download_clients.aria2.url"
SECRET_KEY = "download_clients.aria2.secret"
DIR_KEY = "download_clients.aria2.directory"

SETTINGS_KEYS = (URL_KEY, SECRET_KEY, DIR_KEY)
SECRET_SETTINGS = (SECRET_KEY,)

_KEYS = [
    "gid",
    "status",
    "totalLength",
    "completedLength",
    "dir",
    "files",
    "infoHash",
    "bittorrent",
    "followedBy",
    "errorMessage",
    "numSeeders",
    "seeder",
]

_STATES = {
    "active": "downloading",
    "waiting": "queued",
    "paused": "paused",
    "error": "error",
    "removed": "error",
}


class Aria2Client:
    name = "aria2"

    def __init__(self, base_url: str, secret: str = "", directory: str = "", *, timeout: float = 15.0):
        url = base_url.rstrip("/")
        self.url = url if url.endswith("/jsonrpc") else f"{url}/jsonrpc"
        self.secret = secret
        self.directory = directory
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> Aria2Client | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        if not url:
            return None
        return cls(
            base_url=str(url),
            secret=str(runtime_config.get_with_fallback(SECRET_KEY) or ""),
            directory=str(runtime_config.get_with_fallback(DIR_KEY) or ""),
        )

    def _call(self, method: str, *params: Any) -> Any:
        args = ([f"token:{self.secret}"] if self.secret else []) + list(params)
        body = {"jsonrpc": "2.0", "id": "arcadarr", "method": method, "params": args}
        with httpx.Client(timeout=self._timeout) as h:
            res = h.post(self.url, json=body)
            data = outside_json.of(res) if res.content else {}
            if data.get("error"):
                raise httpx.HTTPError(f"aria2 error: {data['error'].get('message')}")
            res.raise_for_status()
        return data.get("result")

    # ---------- public API ----------

    def test_connection(self) -> tuple[bool, str]:
        try:
            info = self._call("aria2.getVersion") or {}
            return True, tr("Connected to aria2 {value}.", value=info.get("version", "?"))
        except reach.SEND_ERRORS as e:
            if "Unauthorized" in str(e):
                return False, tr("aria2 refused the RPC secret.")
            return False, tr("Error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    def _options(self) -> dict:
        return {"dir": self.directory} if self.directory else {}

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        if magnet_or_url.lower().startswith(("http://", "https://")):
            kind, payload = fetch_torrent(magnet_or_url)
            if kind == "torrent":
                data = bytes(payload)
                self._call("aria2.addTorrent", base64.b64encode(data).decode("ascii"), [], self._options())
                return torrent_info_hash(data)
            magnet_or_url = str(payload)
        gid = self._call("aria2.addUri", [magnet_or_url], self._options())
        return _info_hash_from_magnet(magnet_or_url) or gid

    def _all(self) -> list[dict]:
        return (
            (self._call("aria2.tellActive", _KEYS) or [])
            + (self._call("aria2.tellWaiting", 0, 1000, _KEYS) or [])
            + (self._call("aria2.tellStopped", 0, 1000, _KEYS) or [])
        )

    def list(self) -> list[DownloadJob]:
        out: list[DownloadJob] = []
        for s in self._all():
            if s.get("followedBy"):
                continue  # a magnet's metadata task, replaced by the real download
            bt = s.get("bittorrent") or {}
            if s.get("infoHash") and not bt.get("info"):
                continue  # still fetching a magnet's metadata
            out.append(_status_to_job(s))
        return out

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None:
        for s in self._all():
            if info_hash in (s.get("gid"), (s.get("infoHash") or "").lower()):
                gid = s["gid"]
                if s.get("status") in ("active", "waiting", "paused"):
                    self._call("aria2.forceRemove", gid)
                else:
                    self._call("aria2.removeDownloadResult", gid)


def _name(s: dict) -> str:
    info = (s.get("bittorrent") or {}).get("info") or {}
    if info.get("name"):
        return info["name"]
    files = s.get("files") or []
    path = (files[0].get("path") if files else "") or ""
    return posixpath.basename(path)


def _status_to_job(s: dict) -> DownloadJob:
    total = int(s.get("totalLength") or 0)
    done = int(s.get("completedLength") or 0)
    status = s.get("status") or ""
    finished = status == "complete" or (total > 0 and done >= total)
    if status == "complete":
        state = "completed"
    elif finished and status == "active":
        state = "seeding"
    else:
        state = _STATES.get(status, status)
    seeders = s.get("numSeeders")
    return DownloadJob(
        info_hash=(s.get("infoHash") or "").lower() or s.get("gid"),
        name=_name(s),
        progress=1.0 if finished else ((done / total) if total else 0.0),
        state=state,
        save_path=s.get("dir") or None,
        size_bytes=total or None,
        downloaded_bytes=done or None,
        seeders=int(seeders) if seeders not in (None, "") else None,
    )
