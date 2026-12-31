"""Synology Download Station client (DSM Web API).

Signs in with ``SYNO.API.Auth`` (session ``DownloadStation``) and drives
``SYNO.DownloadStation.Task`` v1: ``list``, ``create`` and ``delete``.
``create`` doesn't return the new task's id, so ``add`` lists the tasks
before and after and takes the new one. Task ids look like ``dbid_123``;
that is the download's id here.

Download Station reports a task's folder relative to the shared folders
(``downloads/arcadarr``). Set the same folder as Arcadarr sees it with a
remote path mapping (Settings > Download Clients). The optional
``destination`` setting chooses the folder for Arcadarr's downloads.

Self-contained: settings keys, HTTP and parsing all live here. Tests
monkeypatch ``DownloadStationClient._api``.
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr
from .base import DownloadJob

URL_KEY = "download_clients.download_station.url"
USER_KEY = "download_clients.download_station.username"
PASS_KEY = "download_clients.download_station.password"
DEST_KEY = "download_clients.download_station.destination"

SETTINGS_KEYS = (URL_KEY, USER_KEY, PASS_KEY, DEST_KEY)
SECRET_SETTINGS = (PASS_KEY,)

TASK_API = "SYNO.DownloadStation.Task"

# Download Station status -> the states the queue watcher and download
# care understand (services.queue_watcher / services.download_care).
_STATES = {
    "finished": "completed",
    "seeding": "seeding",
    "downloading": "downloading",
    "waiting": "queued",
    "paused": "paused",
    "hash_checking": "checking",
    "filehosting_waiting": "queued",
    "extracting": "downloading",
    "finishing": "downloading",
    "error": "error",
}

_ERRORS = {
    400: "No such account or wrong password.",
    401: "That account is disabled.",
    402: "That account isn't allowed to use Download Station.",
    403: "Two-step sign-in is on for that account; use one without it.",
}


class DownloadStationError(httpx.HTTPError):
    pass


class DownloadStationClient:
    name = "download_station"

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
        self.destination = destination.strip("/")
        self._timeout = timeout
        self._sid: str | None = None

    @classmethod
    def from_config(cls) -> DownloadStationClient | None:
        url = runtime_config.get_with_fallback(URL_KEY)
        user = runtime_config.get_with_fallback(USER_KEY)
        if not url or not user:
            return None
        return cls(
            base_url=str(url),
            username=str(user),
            password=str(runtime_config.get_with_fallback(PASS_KEY) or ""),
            destination=str(runtime_config.get_with_fallback(DEST_KEY) or ""),
        )

    def _http(self, path: str, *, params: dict, files: dict | None = None, post: bool = False) -> dict:
        with httpx.Client(timeout=self._timeout) as h:
            url = f"{self.base_url}/webapi/{path}"
            if post or files:
                res = h.post(url, data=params, files=files)
            else:
                res = h.get(url, params=params)
            res.raise_for_status()
            return outside_json.of(res) or {}

    def _login(self) -> str:
        data = self._http(
            "auth.cgi",
            params={
                "api": "SYNO.API.Auth",
                "version": "3",
                "method": "login",
                "account": self.username,
                "passwd": self.password,
                "session": "DownloadStation",
                "format": "sid",
            },
        )
        if not data.get("success"):
            code = (data.get("error") or {}).get("code")
            raise DownloadStationError(_ERRORS.get(code, f"Sign-in failed (code {code})."))
        self._sid = data["data"]["sid"]
        return self._sid

    def _api(self, method: str, *, files: dict | None = None, **params: Any) -> dict:
        """Call SYNO.DownloadStation.Task; returns its ``data``."""
        for attempt in (1, 2):
            sid = self._sid or self._login()
            body = {"api": TASK_API, "version": "1", "method": method, "_sid": sid, **params}
            data = self._http("DownloadStation/task.cgi", params=body, files=files, post=method == "create")
            if data.get("success"):
                return data.get("data") or {}
            code = (data.get("error") or {}).get("code")
            if code in (105, 106, 107, 119) and attempt == 1:  # session expired: sign in again
                self._sid = None
                continue
            raise DownloadStationError(f"Download Station error {code} on {method}.")
        raise DownloadStationError("Download Station kept refusing the session.")  # pragma: no cover

    # ---------- public API ----------

    def test_connection(self) -> tuple[bool, str]:
        try:
            self._login()
            tasks = self._api("list").get("total", 0)
            return True, tr("Connected to Download Station ({tasks} tasks).", tasks=tasks)
        except DownloadStationError as e:
            return False, str(e)
        except httpx.HTTPStatusError as e:
            return False, tr("HTTP {status_code} from the Synology.", status_code=e.response.status_code)
        except reach.SEND_ERRORS as e:
            return False, tr("Network error: {e}", e=e)
        except Exception as e:  # pragma: no cover
            return False, tr("Unexpected error: {e}", e=e)

    def _ids(self) -> set[str]:
        return {t.get("id") for t in self._api("list").get("tasks", []) or [] if t.get("id")}

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        before = self._ids()
        extra = {"destination": self.destination} if self.destination else {}
        self._api("create", uri=magnet_or_url, **extra)
        new = sorted(self._ids() - before)
        return new[-1] if new else None

    def list(self) -> list[DownloadJob]:
        data = self._api("list", additional="detail,transfer")
        out: list[DownloadJob] = []
        for t in data.get("tasks", []) or []:
            detail = (t.get("additional") or {}).get("detail") or {}
            dest = detail.get("destination") or ""
            if self.destination and dest.strip("/") != self.destination:
                continue
            out.append(_task_to_job(t))
        return out

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None:
        # Task API v1 can't delete files; the download stays on the NAS.
        self._api("delete", id=info_hash, force_complete="false")


def _task_to_job(t: dict) -> DownloadJob:
    add = t.get("additional") or {}
    detail = add.get("detail") or {}
    transfer = add.get("transfer") or {}
    size = int(t.get("size") or 0)
    done = int(transfer.get("size_downloaded") or 0)
    status = str(t.get("status") or "").lower()
    state = _STATES.get(status, status)
    complete = state in ("completed", "seeding")
    dest = detail.get("destination") or ""
    return DownloadJob(
        info_hash=t.get("id"),
        name=t.get("title") or "",
        progress=1.0 if complete else ((done / size) if size else 0.0),
        state=state,
        save_path=("/" + dest.strip("/")) if dest else None,
        size_bytes=size or None,
        downloaded_bytes=done or None,
    )
