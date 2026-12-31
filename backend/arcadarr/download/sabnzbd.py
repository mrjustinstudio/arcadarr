"""SABnzbd Usenet download client.

SABnzbd's API is a query-string-driven endpoint at ``/sabnzbd/api``.
Auth is the ``apikey`` query param. NZB-based downloads don't have an
info-hash; we synthesise a stable id from SABnzbd's ``nzo_id`` so the
queue watcher can match them.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import DownloadJob

URL_KEY = "download_clients.sabnzbd.url"
KEY_KEY = "download_clients.sabnzbd.api_key"


class SABnzbdClient:
    name = "sabnzbd"

    def __init__(self, base_url: str, api_key: str, *, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._timeout = timeout

    @classmethod
    def from_config(cls) -> SABnzbdClient | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        key = runtime_config.get_with_fallback(KEY_KEY)
        if not url or not key:
            return None
        return cls(base_url=str(url), api_key=str(key))

    def _request(self, params: dict[str, Any]) -> Any:
        params = {**params, "apikey": self.api_key, "output": "json"}
        with httpx.Client(timeout=self._timeout) as h:
            res = h.get(f"{self.base_url}/sabnzbd/api", params=params)
            res.raise_for_status()
            data = outside_json.of(res) or {}
            if isinstance(data, dict) and data.get("status") is False:
                raise httpx.HTTPError(f"SABnzbd error: {data.get('error')}")
            return data

    # ---------- public API ----------

    def test_connection(self) -> tuple[bool, str]:
        try:
            data = self._request({"mode": "version"})
            version = data.get("version", "?") if isinstance(data, dict) else "?"
            return True, tr("Connected to SABnzbd {version}.", version=version)
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from SABnzbd.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        data = self._request({"mode": "addurl", "name": magnet_or_url, "cat": category})
        ids = (data or {}).get("nzo_ids") or []
        return ids[0] if ids else None

    def list(self) -> list[DownloadJob]:
        queued = self._request({"mode": "queue"})
        history = self._request({"mode": "history"})
        out: list[DownloadJob] = []
        for slot in (queued or {}).get("queue", {}).get("slots", []) or []:
            out.append(_queue_slot_to_job(slot))
        for slot in (history or {}).get("history", {}).get("slots", []) or []:
            out.append(_history_slot_to_job(slot))
        return out

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None:
        self._request(
            {
                "mode": "queue",
                "name": "delete",
                "value": info_hash,
                "del_files": "1" if delete_files else "0",
            }
        )


def _pct(val) -> float:
    try:
        return float(val) / 100.0
    except (TypeError, ValueError):
        return 0.0


def _queue_slot_to_job(slot: dict) -> DownloadJob:
    return DownloadJob(
        info_hash=slot.get("nzo_id"),
        name=slot.get("filename") or "",
        progress=_pct(slot.get("percentage")),
        state=str(slot.get("status") or "").lower(),
        save_path=None,
        size_bytes=int(_mb_to_bytes(slot.get("mb"))),
        downloaded_bytes=int(_mb_to_bytes(slot.get("mb_left", 0)) or 0) or None,
        eta_seconds=None,
    )


def _history_slot_to_job(slot: dict) -> DownloadJob:
    return DownloadJob(
        info_hash=slot.get("nzo_id"),
        name=slot.get("name") or "",
        progress=1.0 if slot.get("status") == "Completed" else 0.0,
        state=str(slot.get("status") or "").lower(),
        save_path=slot.get("storage"),
        size_bytes=int(slot.get("bytes") or 0) or None,
    )


def _mb_to_bytes(v: Any) -> int:
    try:
        return int(float(v) * 1024 * 1024)
    except (TypeError, ValueError):
        return 0
