"""Torrent Blackhole and Usenet Blackhole "clients".

For download programs Arcadarr can't talk to: Arcadarr writes each release
into a watch folder the program picks up (``.torrent`` or ``.magnet`` for
torrents, ``.nzb`` for Usenet), then waits for the finished download to
appear in a completed folder under the same name, as Sonarr and Radarr's
blackhole clients do.

What was sent is remembered in ``<data dir>/blackhole/<client>.json`` (id ->
name), so the queue watcher can match a finished download to its grab.
A download is "completed" once its file or folder exists and hasn't
changed for ``SETTLE_SECONDS``; until then it's "queued", which download
care never counts as stalled (the program may take its time).

Self-contained: settings keys, files and HTTP all live here. Tests point
the folders at ``tmp_path`` and swap ``_fetch_client``'s transport.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from .. import runtime_config
from ..config import settings
from ..words import tr
from .base import DownloadJob
from .qbittorrent import DownloadRefused, _info_hash_from_magnet, fetch_torrent
from .torrentfile import torrent_info_hash, torrent_name

SETTLE_SECONDS = 60
MAX_NZB_BYTES = 50 * 1024 * 1024

TORRENT_WATCH_KEY = "download_clients.torrent_blackhole.watch_folder"
TORRENT_DONE_KEY = "download_clients.torrent_blackhole.completed_folder"
TORRENT_MAGNET_KEY = "download_clients.torrent_blackhole.save_magnet_files"
USENET_WATCH_KEY = "download_clients.usenet_blackhole.watch_folder"
USENET_DONE_KEY = "download_clients.usenet_blackhole.completed_folder"

SETTINGS_KEYS = (TORRENT_WATCH_KEY, TORRENT_DONE_KEY, TORRENT_MAGNET_KEY, USENET_WATCH_KEY, USENET_DONE_KEY)
SECRET_SETTINGS: tuple[str, ...] = ()

_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _safe(name: str) -> str:
    name = _UNSAFE.sub("_", name).strip(" .")
    return name[:200] or "download"


def _fetch_client() -> httpx.Client:
    """HTTP client for fetching .nzb files (tests swap the transport)."""
    return httpx.Client(timeout=90.0, follow_redirects=True)


class _Blackhole:
    name = ""

    def __init__(self, watch_folder: str, completed_folder: str):
        self.watch = Path(watch_folder)
        self.completed = Path(completed_folder)

    # ---- what was sent ----

    def _state_file(self) -> Path:
        return settings.data_dir / "blackhole" / f"{self.name}.json"

    def _load(self) -> dict[str, dict]:
        try:
            return json.loads(self._state_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self, entries: dict[str, dict]) -> None:
        f = self._state_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries, indent=1), encoding="utf-8")
        tmp.replace(f)

    def _remember(self, job_id: str, name: str, watch_file: Path) -> None:
        entries = self._load()
        entries[job_id] = {"name": name, "file": watch_file.name, "added": int(time.time())}
        self._save(entries)

    def _write(self, filename: str, data: bytes) -> Path:
        self.watch.mkdir(parents=True, exist_ok=True)
        target = self.watch / filename
        tmp = self.watch / f".{filename}.part"
        tmp.write_bytes(data)
        tmp.replace(target)  # appear whole, so the program never reads half a file
        return target

    def _finished(self, name: str) -> Path | None:
        """Where the program puts ``name`` when it's done: strictly inside
        the completed folder, or None. A release named ".." or with a path
        in it must not point anywhere else."""
        root = self.completed.resolve()
        try:
            path = (self.completed / name).resolve()
        except (OSError, ValueError):
            return None
        return path if path != root and root in path.parents else None

    # ---- client surface ----

    def test_connection(self) -> tuple[bool, str]:
        for label, folder in (("Watch", self.watch), ("Completed", self.completed)):
            if not folder.is_dir():
                return False, tr("{label} folder not found: {folder}", label=label, folder=folder)
        probe = self.watch / ".arcadarr-write-test"
        try:
            probe.write_text("ok")
            probe.unlink()
        except OSError as e:
            return False, tr("Can't write to the watch folder: {e}", e=e)
        return True, tr("Both folders are there and the watch folder is writable.")

    def list(self) -> list[DownloadJob]:
        now = time.time()
        out: list[DownloadJob] = []
        for job_id, e in self._load().items():
            path = self._finished(e["name"])
            state, progress, size = "queued", 0.0, None
            if path is not None and path.exists():
                newest, size = _newest_and_size(path)
                if now - newest >= SETTLE_SECONDS:
                    state, progress = "completed", 1.0
                else:
                    state = "downloading"
            out.append(
                DownloadJob(
                    info_hash=job_id,
                    name=e["name"],
                    progress=progress,
                    state=state,
                    save_path=str(self.completed),
                    content_path=str(path) if path is not None and path.exists() else None,
                    size_bytes=size,
                )
            )
        return out

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None:
        entries = self._load()
        e = entries.pop(info_hash, None)
        if e is None:
            return
        self._save(entries)
        try:
            (self.watch / e.get("file", "")).unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
        if delete_files:
            from ..services import library_folders

            target = self._finished(e["name"])
            if target is not None and not library_folders.holds_a_library_folder(target):
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target, ignore_errors=True)
                elif target.exists():
                    target.unlink()


def _newest_and_size(path: Path) -> tuple[float, int]:
    if path.is_file():
        st = path.stat()
        return st.st_mtime, st.st_size
    newest, total = path.stat().st_mtime, 0
    for f in path.rglob("*"):
        try:
            st = f.stat()
        except OSError:
            continue
        newest = max(newest, st.st_mtime)
        if f.is_file():
            total += st.st_size
    return newest, total


class TorrentBlackholeClient(_Blackhole):
    """Writes .torrent (or .magnet) files to a folder a torrent program watches."""

    name = "torrent_blackhole"

    def __init__(self, watch_folder: str, completed_folder: str, save_magnet_files: bool = True):
        super().__init__(watch_folder, completed_folder)
        self.save_magnet_files = save_magnet_files

    @classmethod
    def from_config(cls) -> TorrentBlackholeClient | None:
        watch = runtime_config.get_with_fallback(TORRENT_WATCH_KEY)
        done = runtime_config.get_with_fallback(TORRENT_DONE_KEY)
        if not watch or not done:
            return None
        magnets = str(runtime_config.get_with_fallback(TORRENT_MAGNET_KEY) or "true").lower()
        return cls(str(watch), str(done), save_magnet_files=magnets not in ("false", "0", "no"))

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        if magnet_or_url.lower().startswith(("http://", "https://")):
            kind, payload = fetch_torrent(magnet_or_url)
            if kind == "torrent":
                data = bytes(payload)
                info_hash = torrent_info_hash(data)
                name = torrent_name(data) or info_hash
                f = self._write(f"{_safe(name)}.torrent", data)
                self._remember(info_hash, name, f)
                return info_hash
            magnet_or_url = str(payload)
        info_hash = _info_hash_from_magnet(magnet_or_url)
        if info_hash is None:
            raise DownloadRefused("Not a magnet link or torrent download")
        if not self.save_magnet_files:
            raise DownloadRefused("Release is a magnet link and saving .magnet files is turned off")
        dn = parse_qs(urlparse(magnet_or_url).query).get("dn", [""])[0]
        name = dn or info_hash
        f = self._write(f"{_safe(name)}.magnet", magnet_or_url.encode("utf-8"))
        self._remember(info_hash, name, f)
        return info_hash


class UsenetBlackholeClient(_Blackhole):
    """Writes .nzb files to a folder a Usenet program watches."""

    name = "usenet_blackhole"

    @classmethod
    def from_config(cls) -> UsenetBlackholeClient | None:
        watch = runtime_config.get_with_fallback(USENET_WATCH_KEY)
        done = runtime_config.get_with_fallback(USENET_DONE_KEY)
        if not watch or not done:
            return None
        return cls(str(watch), str(done))

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        if not magnet_or_url.lower().startswith(("http://", "https://")):
            raise DownloadRefused("Usenet Blackhole needs an .nzb download link")
        with _fetch_client() as c:
            r = c.get(magnet_or_url)
        body = r.content
        if r.status_code != 200:
            raise DownloadRefused(f"Download refused (HTTP {r.status_code})")
        if len(body) > MAX_NZB_BYTES or b"<nzb" not in body[:4096].lower():
            raise DownloadRefused("Download was not an .nzb file")
        name = _nzb_name(magnet_or_url, r.headers.get("content-disposition", ""))
        # (a short name for the download job, not for security)
        # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
        job_id = "nzb-" + hashlib.sha1(magnet_or_url.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]
        f = self._write(f"{name}.nzb", body)
        # Usenet programs name the finished folder after the .nzb file.
        self._remember(job_id, name, f)
        return job_id


def _nzb_name(url: str, disposition: str) -> str:
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", disposition, re.I)
    if m:
        name = unquote(m.group(1))
    else:
        q = parse_qs(urlparse(url).query)
        name = (q.get("file") or q.get("title") or [""])[0] or Path(urlparse(url).path).name
    name = re.sub(r"\.nzb$", "", name.strip(), flags=re.I)
    # (a file name when the .nzb has none, not for security)
    # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    return _safe(name or hashlib.sha1(url.encode("utf-8"), usedforsecurity=False).hexdigest()[:16])
