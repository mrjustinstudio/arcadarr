"""qBittorrent download client (Web API v2).

Auth: ``POST /api/v2/auth/login`` with ``username`` + ``password`` in the
form body, returns ``Ok.`` and sets a ``SID`` cookie. We keep a single
httpx.Client for the lifetime of an instance so the cookie stays warm.

Tests monkeypatch ``QBittorrentClient._request`` to return canned data.
"""

from __future__ import annotations

import base64
import re
from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import DownloadJob
from .torrentfile import looks_like_torrent, torrent_info_hash

URL_KEY = "download_clients.qbittorrent.url"
USER_KEY = "download_clients.qbittorrent.username"
PASS_KEY = "download_clients.qbittorrent.password"

# A .torrent file is a few hundred KB at most; refuse anything far bigger.
MAX_TORRENT_BYTES = 20 * 1024 * 1024


class DownloadRefused(RuntimeError):
    """The indexer refused the download, or sent something that isn't a
    torrent. The message carries the indexer's own reason."""


def _reason(text: str) -> str:
    """Short, single-line reason from an error page (query strings hidden,
    since indexer links carry API keys)."""
    t = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", text or "")
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\?\S*", "?...", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:300] or "no details"


def _fetch_client() -> httpx.Client:
    """HTTP client for fetching .torrent files (tests swap the transport)."""
    return httpx.Client(timeout=90.0, follow_redirects=False)


def fetch_torrent(url: str) -> tuple[str, bytes | str]:
    """GET a .torrent URL (e.g. Prowlarr's download link).

    Returns ("torrent", bytes), or ("magnet", uri) when the indexer redirects
    to a magnet link. Raises DownloadRefused with the indexer's reason when
    the download is refused or isn't a torrent file.
    """
    with _fetch_client() as c:
        for _ in range(6):
            with c.stream("GET", url) as r:
                if r.is_redirect:
                    loc = r.headers.get("location", "")
                    if loc.lower().startswith("magnet:"):
                        return "magnet", loc
                    url = str(r.url.join(loc))
                    continue
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_TORRENT_BYTES:
                        raise DownloadRefused("Download was too big to be a torrent file")
                text = body[:20000].decode("utf-8", "replace")
                if r.status_code != 200:
                    raise DownloadRefused(f"Download refused (HTTP {r.status_code}): {_reason(text)}")
                if not looks_like_torrent(body):
                    raise DownloadRefused(f"Download was not a torrent file: {_reason(text)}")
                return "torrent", body
    raise DownloadRefused("Download redirected too many times")


class QBittorrentClient:
    name = "qbittorrent"

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        *,
        timeout: float = 15.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self._timeout = timeout
        self._client: httpx.Client | None = None
        self._authed = False

    @classmethod
    def from_config(cls) -> QBittorrentClient | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        user = runtime_config.get_with_fallback(USER_KEY) or "admin"
        pwd = runtime_config.get_with_fallback(PASS_KEY) or ""
        if not url:
            return None
        return cls(base_url=str(url), username=str(user), password=str(pwd))

    # ---------- HTTP plumbing ----------

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=self._timeout, follow_redirects=True)
        return self._client

    def _login(self) -> None:
        if self._authed:
            return
        res = self._http().post(
            f"{self.base_url}/api/v2/auth/login",
            data={"username": self.username, "password": self.password},
            headers={"Referer": self.base_url},
        )
        res.raise_for_status()
        if res.text.strip() != "Ok.":
            raise httpx.HTTPError("qBittorrent login refused")
        self._authed = True

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        self._login()
        h = self._http()
        res = h.request(method, f"{self.base_url}{path}", **kwargs)
        if res.status_code == 403:
            # session expired — log in again and retry once
            self._authed = False
            self._login()
            res = h.request(method, f"{self.base_url}{path}", **kwargs)
        res.raise_for_status()
        return res

    # ---------- public API ----------

    def test_connection(self) -> tuple[bool, str]:
        try:
            res = self._request("GET", "/api/v2/app/version")
            return True, tr("Connected to qBittorrent {value}.", value=res.text.strip())
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from qBittorrent.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        """Send a release to qBittorrent and return its info hash.

        A .torrent link is downloaded here rather than handed to qBittorrent:
        qBittorrent fetches links in the background, so Arcadarr never learned
        the torrent's hash (and never imported it), and a refused download was
        lost without a word. Now the hash comes from the file itself, and a
        refusal raises DownloadRefused with the indexer's reason, which the
        grab sweep records on the failed grab.
        """
        if magnet_or_url.lower().startswith(("http://", "https://")):
            kind, payload = fetch_torrent(magnet_or_url)
            if kind == "torrent":
                return self._add_torrent_file(bytes(payload), category=category)
            magnet_or_url = str(payload)
        res = self._request(
            "POST",
            "/api/v2/torrents/add",
            data={
                "urls": magnet_or_url,
                "category": category,
                "autoTMM": "false",
            },
        )
        info_hash = _info_hash_from_magnet(magnet_or_url)
        if res.text.strip().lower() == "fails." and not self._has(info_hash):
            raise DownloadRefused("qBittorrent rejected the magnet link")
        return info_hash

    def _add_torrent_file(self, torrent: bytes, *, category: str) -> str:
        info_hash = torrent_info_hash(torrent)
        res = self._request(
            "POST",
            "/api/v2/torrents/add",
            data={"category": category, "autoTMM": "false"},
            files={"torrents": (f"{info_hash}.torrent", torrent, "application/x-bittorrent")},
        )
        # "Fails." also means "already added"; that counts as added.
        if res.text.strip().lower() == "fails." and not self._has(info_hash):
            raise DownloadRefused("qBittorrent rejected the torrent file")
        return info_hash

    def _has(self, info_hash: str | None) -> bool:
        if not info_hash:
            return False
        res = self._request("GET", "/api/v2/torrents/info", params={"hashes": info_hash})
        return bool(outside_json.of(res))

    def list(self) -> list[DownloadJob]:
        res = self._request("GET", "/api/v2/torrents/info", params={"category": "arcadarr"})
        rows = outside_json.of(res) or []
        return [_to_job(r) for r in rows]

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None:
        self._request(
            "POST",
            "/api/v2/torrents/delete",
            data={
                "hashes": info_hash,
                "deleteFiles": "true" if delete_files else "false",
            },
        )

    def set_share_limits(self, info_hash: str, ratio: float, minutes: int, inactive_minutes: int) -> None:
        """Per-torrent seeding goal (-2 = the client's global setting, -1 = no limit)."""
        self._request(
            "POST",
            "/api/v2/torrents/setShareLimits",
            data={
                "hashes": info_hash,
                "ratioLimit": str(ratio),
                "seedingTimeLimit": str(int(minutes)),
                "inactiveSeedingTimeLimit": str(int(inactive_minutes)),
            },
        )

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
            self._authed = False


# ---------- helpers ----------


def _to_job(row: dict[str, Any]) -> DownloadJob:
    progress = float(row.get("progress") or 0.0)
    return DownloadJob(
        info_hash=row.get("hash"),
        name=row.get("name") or "",
        progress=progress,
        state=str(row.get("state") or "").lower(),
        save_path=row.get("save_path") or row.get("content_path"),
        size_bytes=int(row.get("size") or 0) or None,
        downloaded_bytes=int(row.get("downloaded") or 0) or None,
        eta_seconds=int(row.get("eta") or 0) or None,
        seeders=row.get("num_seeds"),
        content_path=row.get("content_path"),
        ratio_limit=row.get("ratio_limit"),
        seeding_time_limit=row.get("seeding_time_limit"),
    )


def _info_hash_from_magnet(uri: str) -> str | None:
    """Info hash (lower-case hex) from a magnet URI, hex or base32 form.
    None if it isn't a magnet link or has no btih."""
    if not uri.startswith("magnet:"):
        return None
    m = re.search(r"xt=urn:btih:([0-9A-Za-z]+)", uri)
    if not m:
        return None
    value = m.group(1)
    if len(value) == 40 and re.fullmatch(r"[0-9a-fA-F]{40}", value):
        return value.lower()
    if len(value) == 32:
        try:
            return base64.b32decode(value.upper()).hex()
        except ValueError:
            return None
    return None
