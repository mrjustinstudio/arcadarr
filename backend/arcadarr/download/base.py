"""``DownloadClient`` Protocol + ``DownloadJob`` shared type.

Each concrete client is a thin wrapper around the upstream HTTP API.
The HTTP layer is intentionally a small set of methods so tests can
monkeypatch them without touching network code.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass
class DownloadJob:
    info_hash: str | None
    name: str
    progress: float  # 0.0 – 1.0
    state: str  # client-native string, lowercased
    save_path: str | None
    size_bytes: int | None
    downloaded_bytes: int | None = None
    # Where the client keeps this download's files (a file or a folder), as
    # the client sees it. qBittorrent reports it; others leave it None and
    # save_path / name is used instead.
    content_path: str | None = None
    # The torrent's own share limits, when the client reports them
    # (qBittorrent: ratio -2 = use global, -1 = no limit; minutes likewise).
    ratio_limit: float | None = None
    seeding_time_limit: int | None = None
    eta_seconds: int | None = None
    seeders: int | None = None


@runtime_checkable
class DownloadClient(Protocol):
    name: str

    @classmethod
    def from_config(cls) -> DownloadClient | None: ...

    def test_connection(self) -> tuple[bool, str]: ...

    def add(self, magnet_or_url: str, *, category: str = "arcadarr") -> str | None:
        """Submit a torrent / NZB. Returns the info hash (when known)."""
        ...

    def list(self) -> list[DownloadJob]: ...

    def remove(self, info_hash: str, *, delete_files: bool = False) -> None: ...
