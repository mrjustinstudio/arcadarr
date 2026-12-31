"""NZBGet Usenet download client (JSON-RPC).

NZBGet answers JSON-RPC at ``<url>/jsonrpc`` with HTTP basic auth (the
``ControlUsername`` / ``ControlPassword`` from its settings). ``append``
takes the NZB's URL directly (NZBGet 13+) and returns the new NZBID, which
we use as the download's id, as SABnzbd's ``nzo_id`` is used.

Self-contained: settings keys, HTTP and parsing all live here. Tests
monkeypatch ``NZBGetClient._call``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import DownloadJob

URL_KEY = "download_clients.nzbget.url"
USER_KEY = "download_clients.nzbget.username"
PASS_KEY = "download_clients.nzbget.password"

SETTINGS_KEYS = (URL_KEY, USER_KEY, PASS_KEY)
SECRET_SETTINGS = (PASS_KEY,)


class NZBGetClient:
    name = "nzbget"

    def __init__(self, base_url: str, username: str = "", password: str = "", *, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> NZBGetClient | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        if not url:
            return None
        return cls(
            base_url=str(url),
            username=str(runtime_config.get_with_fallback(USER_KEY) or ""),
            password=str(runtime_config.get_with_fallback(PASS_KEY) or ""),
        )

    def _call(self, method: str, *params: Any) -> Any:
        auth = (self.username, self.password) if self.username or self.password else None
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)}
        with httpx.Client(timeout=self._timeout, auth=auth) as h:
            res = h.post(f"{self.base_url}/jsonrpc", json=body)
            res.raise_for_status()
            data = outside_json.of(res) or {}
        if data.get("error"):
            err = data["error"]
            msg = err.get("message", err) if isinstance(err, dict) else err
            raise httpx.HTTPError(f"NZBGet error: {msg}")
        return data.get("result")

    # ---------- public API ----------

    def test_connection(self) -> tuple[bool, str]:
        try:
            return True, tr("Connected to NZBGet {value}.", value=self._call("version"))
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                return False, tr("NZBGet refused the user name or password.")
            return False, tr("HTTP {status_code} from NZBGet.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        # append(NZBFilename, Content, Category, Priority, AddToTop, AddPaused,
        #        DupeKey, DupeScore, DupeMode, PPParameters)
        nzb_id = self._call("append", "", magnet_or_url, category, 0, False, False, "", 0, "SCORE", [])
        if not nzb_id or int(nzb_id) <= 0:
            raise httpx.HTTPError("NZBGet refused the NZB")
        return str(nzb_id)

    def list(self) -> list[DownloadJob]:
        out: list[DownloadJob] = []
        for g in self._call("listgroups", 0) or []:
            out.append(_group_to_job(g))
        for h in self._call("history", False) or []:
            if (h.get("Kind") or "NZB") == "NZB":
                out.append(_history_to_job(h))
        return out

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None:
        ids = [int(info_hash)]
        queued = {str(g.get("NZBID")) for g in self._call("listgroups", 0) or []}
        if info_hash in queued:
            self._call("editqueue", "GroupFinalDelete" if delete_files else "GroupDelete", "", ids)
        else:
            self._call("editqueue", "HistoryFinalDelete" if delete_files else "HistoryDelete", "", ids)


def _mb(v: Any) -> int:
    try:
        return int(float(v) * 1024 * 1024)
    except (TypeError, ValueError):
        return 0


def _group_to_job(g: dict) -> DownloadJob:
    total = _mb(g.get("FileSizeMB"))
    left = _mb(g.get("RemainingSizeMB"))
    status = str(g.get("Status") or "").lower()
    return DownloadJob(
        info_hash=str(g.get("NZBID")),
        name=g.get("NZBName") or "",
        progress=((total - left) / total) if total else 0.0,
        # PAUSED / QUEUED count as held, not stalled (services.download_care).
        state="paused" if status == "paused" else ("queued" if status == "queued" else status),
        save_path=g.get("DestDir") or None,
        size_bytes=total or None,
        downloaded_bytes=(total - left) or None,
    )


def _history_to_job(h: dict) -> DownloadJob:
    status = str(h.get("Status") or "")
    ok = status.upper().startswith("SUCCESS")
    failed = status.upper().startswith(("FAILURE", "DELETED"))
    path = h.get("FinalDir") or h.get("DestDir") or None
    return DownloadJob(
        info_hash=str(h.get("NZBID")),
        name=h.get("Name") or h.get("NZBName") or "",
        progress=1.0 if ok else 0.0,
        state="completed" if ok else ("error" if failed else status.lower()),
        save_path=path,
        # The final folder is the download itself.
        content_path=path,
        size_bytes=_mb(h.get("FileSizeMB")) or None,
    )
