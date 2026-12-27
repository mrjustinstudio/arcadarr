"""Download client registry + ``get_active_client`` selector.

Every supported client class lives in ``CLIENTS``. ``get_active_client``
reads ``download_clients.primary`` from runtime_config and returns the
configured client instance (or ``None`` when nothing is wired or the
chosen client isn't configured).

Auto-grab and the queue watcher operate on the active client. Manual
import keeps working with no client configured.
"""

from __future__ import annotations

from .. import runtime_config
from . import aria2, blackhole, download_station, flood, nzbget, rtorrent
from .aria2 import Aria2Client
from .base import DownloadClient, DownloadJob
from .blackhole import TorrentBlackholeClient, UsenetBlackholeClient
from .deluge import DelugeClient
from .download_station import DownloadStationClient
from .flood import FloodClient
from .nzbget import NZBGetClient
from .qbittorrent import QBittorrentClient
from .rtorrent import RTorrentClient
from .sabnzbd import SABnzbdClient
from .transmission import TransmissionClient

PRIMARY_KEY = "download_clients.primary"


class DownloadClientUnavailable(Exception):
    """Raised when no client is configured or the configured one
    can't satisfy a request."""


CLIENTS: dict[str, type] = {
    QBittorrentClient.name: QBittorrentClient,
    DelugeClient.name: DelugeClient,
    TransmissionClient.name: TransmissionClient,
    SABnzbdClient.name: SABnzbdClient,
    NZBGetClient.name: NZBGetClient,
    RTorrentClient.name: RTorrentClient,
    DownloadStationClient.name: DownloadStationClient,
    FloodClient.name: FloodClient,
    Aria2Client.name: Aria2Client,
    TorrentBlackholeClient.name: TorrentBlackholeClient,
    UsenetBlackholeClient.name: UsenetBlackholeClient,
}

# Settings keys of the clients that declare their own (newer, self-contained
# modules list SETTINGS_KEYS / SECRET_SETTINGS); api.settings adds them to its
# allowlist and masks the secrets.
_SELF_DESCRIBING = (nzbget, rtorrent, download_station, flood, aria2, blackhole)
SETTINGS_KEYS: frozenset[str] = frozenset(k for m in _SELF_DESCRIBING for k in m.SETTINGS_KEYS)
SECRET_SETTINGS: frozenset[str] = frozenset(k for m in _SELF_DESCRIBING for k in m.SECRET_SETTINGS)

# Fallback order when download_clients.primary is unset: torrent clients,
# then Usenet, then the blackhole folders.
FALLBACK_ORDER = (
    "qbittorrent",
    "deluge",
    "transmission",
    "rtorrent",
    "flood",
    "download_station",
    "aria2",
    "sabnzbd",
    "nzbget",
    "torrent_blackhole",
    "usenet_blackhole",
)


def configured_clients() -> dict[str, DownloadClient]:
    out: dict[str, DownloadClient] = {}
    for name, cls in CLIENTS.items():
        try:
            inst = cls.from_config()
        except Exception:
            inst = None
        if inst is not None:
            out[name] = inst
    return out


def get_active_client() -> DownloadClient | None:
    """Return the active client based on ``download_clients.primary``,
    falling back to the first configured client when nothing is
    explicitly chosen."""
    configured = configured_clients()
    if not configured:
        return None
    chosen = runtime_config.get_with_fallback(PRIMARY_KEY)
    if chosen and chosen in configured:
        return configured[chosen]
    for name in FALLBACK_ORDER:
        if name in configured:
            return configured[name]
    # Shouldn't reach here, but keep mypy happy.
    return next(iter(configured.values()))


__all__ = [
    "CLIENTS",
    "DownloadClient",
    "DownloadClientUnavailable",
    "DownloadJob",
    "configured_clients",
    "get_active_client",
]
