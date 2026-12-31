"""rTorrent / ruTorrent download client (XML-RPC over HTTP).

rTorrent speaks XML-RPC, usually published over HTTP by the web server in
front of it: ``http://host/RPC2`` for a plain setup, or ruTorrent's
``http://host/rutorrent/plugins/httprpc/action.php`` (set the full address,
path included, in the URL field). Basic auth when the web server asks.

Torrents are tagged with ``d.custom1 = arcadarr`` (ruTorrent shows custom1
as the label), and only those are listed. rTorrent's API can't delete a
torrent's data, so ``remove`` takes the torrent out of rTorrent and leaves
its files.

Self-contained: settings keys, HTTP and parsing all live here. Tests
monkeypatch ``RTorrentClient._call``.
"""

from __future__ import annotations

import xmlrpc.client
from typing import Any

import httpx

from .. import runtime_config
from ..services import reach
from ..words import tr
from .base import DownloadJob
from .qbittorrent import DownloadRefused, _info_hash_from_magnet, fetch_torrent
from .torrentfile import torrent_info_hash

URL_KEY = "download_clients.rtorrent.url"
USER_KEY = "download_clients.rtorrent.username"
PASS_KEY = "download_clients.rtorrent.password"
DIR_KEY = "download_clients.rtorrent.directory"

SETTINGS_KEYS = (URL_KEY, USER_KEY, PASS_KEY, DIR_KEY)
SECRET_SETTINGS = (PASS_KEY,)

_FIELDS = (
    "d.hash=",
    "d.name=",
    "d.size_bytes=",
    "d.completed_bytes=",
    "d.complete=",
    "d.state=",
    "d.is_active=",
    "d.directory=",
    "d.base_path=",
    "d.custom1=",
    "d.message=",
    "d.hashing=",
)


class RTorrentClient:
    name = "rtorrent"

    def __init__(
        self,
        url: str,
        username: str = "",
        password: str = "",
        directory: str = "",
        *,
        timeout: float = 20.0,
    ):
        self.url = url.rstrip("/")
        if self.url.count("/") <= 2:  # bare host: rTorrent's usual mount point
            self.url += "/RPC2"
        self.username = username
        self.password = password
        self.directory = directory
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> RTorrentClient | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        if not url:
            return None
        return cls(
            url=str(url),
            username=str(runtime_config.get_with_fallback(USER_KEY) or ""),
            password=str(runtime_config.get_with_fallback(PASS_KEY) or ""),
            directory=str(runtime_config.get_with_fallback(DIR_KEY) or ""),
        )

    def _call(self, method: str, *params: Any) -> Any:
        body = xmlrpc.client.dumps(tuple(params), method, allow_none=False)
        auth = (self.username, self.password) if self.username or self.password else None
        with httpx.Client(timeout=self._timeout, auth=auth) as h:
            res = h.post(self.url, content=body.encode("utf-8"), headers={"Content-Type": "text/xml"})
            res.raise_for_status()
        try:
            (result,), _ = xmlrpc.client.loads(res.content)
        except xmlrpc.client.Fault as f:
            raise httpx.HTTPError(f"rTorrent error: {f.faultString}") from f
        return result

    # ---------- public API ----------

    def test_connection(self) -> tuple[bool, str]:
        try:
            return True, tr("Connected to rTorrent {value}.", value=self._call("system.client_version"))
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                return False, tr("rTorrent's web server refused the user name or password.")
            return False, tr("HTTP {status_code} from rTorrent.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:
            return False, tr("Not an rTorrent XML-RPC address: {e}", e=e)

    def _commands(self, category: str) -> list[str]:
        cmds = [f"d.custom1.set={category}"]
        if self.directory:
            cmds.append(f"d.directory.set={self.directory}")
        return cmds

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        if magnet_or_url.lower().startswith(("http://", "https://")):
            kind, payload = fetch_torrent(magnet_or_url)
            if kind == "torrent":
                data = bytes(payload)
                self._call("load.raw_start", "", xmlrpc.client.Binary(data), *self._commands(category))
                return torrent_info_hash(data)
            magnet_or_url = str(payload)
        info_hash = _info_hash_from_magnet(magnet_or_url)
        if info_hash is None:
            raise DownloadRefused("Not a magnet link or torrent download")
        self._call("load.start", "", magnet_or_url, *self._commands(category))
        return info_hash

    def list(self) -> list[DownloadJob]:
        rows = self._call("d.multicall2", "", "main", *_FIELDS) or []
        out: list[DownloadJob] = []
        for row in rows:
            d = dict(zip((f[2:-1] for f in _FIELDS), row, strict=False))
            if (d.get("custom1") or "") != "arcadarr":
                continue
            out.append(_row_to_job(d))
        return out

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None:
        # rTorrent can't delete data over XML-RPC; the files stay.
        self._call("d.erase", info_hash.upper())


def _row_to_job(d: dict) -> DownloadJob:
    size = int(d.get("size_bytes") or 0)
    done = int(d.get("completed_bytes") or 0)
    complete = bool(d.get("complete"))
    started = bool(d.get("state"))
    # d.message is mostly tracker chatter ("timed out"), so it never marks a
    # download as failed here; a stuck one is caught by the stall timer.
    if int(d.get("hashing") or 0):
        state = "checking"
    elif complete:
        state = "seeding" if started else "completed"
    else:
        state = "downloading" if started else "stopped"
    return DownloadJob(
        info_hash=str(d.get("hash") or "").lower() or None,
        name=d.get("name") or "",
        progress=1.0 if complete else ((done / size) if size else 0.0),
        state=state,
        save_path=d.get("directory") or None,
        # base_path is the torrent's own file or folder; empty while stopped.
        content_path=d.get("base_path") or None,
        size_bytes=size or None,
        downloaded_bytes=done or None,
    )
