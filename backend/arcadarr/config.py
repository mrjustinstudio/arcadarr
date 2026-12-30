"""Environment-driven settings.

The single knob users care about is ``ARCADARR_DATA_DIR``. Everything else
has a sensible default.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LEGACY_DATA_DIR = Path("./data")

# How the data folder was chosen: "env" (ARCADARR_DATA_DIR or .env),
# "legacy" (an existing ./data from before per-user folders) or "user"
# (the per-user default). Set by ``default_data_dir``.
data_dir_source = "env"


def user_data_dir() -> Path:
    """The per-user data folder for a pip/pipx install."""
    home = Path.home()
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else home / "AppData" / "Local") / "Arcadarr"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Arcadarr"
    base = os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else home / ".local" / "share") / "arcadarr"


def default_data_dir() -> Path:
    """Used only when ARCADARR_DATA_DIR isn't set (Docker, Helm, Homebrew
    and the other packages all set it). An existing ./data with a
    database keeps working; otherwise the per-user folder."""
    global data_dir_source
    if (LEGACY_DATA_DIR / "arcadarr.db").exists():
        data_dir_source = "legacy"
        return LEGACY_DATA_DIR
    data_dir_source = "user"
    return user_data_dir()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ARCADARR_",
        env_file=".env",
        extra="ignore",
    )

    data_dir: Path = Field(default_factory=default_data_dir)
    library_dir: Path | None = None
    # ES-DE's downloaded_media folder, for box art of scanned games. Unset:
    # found in the library folder (services.local_media).
    media_dir: Path | None = None
    # Look up missing box art on IGDB by itself at start and after scans
    # (when there's an IGDB key). Off: only the Settings button does it.
    box_art_auto: bool = True
    # Serve under a sub-path behind a reverse proxy, e.g. "/arcadarr".
    # Wins over Settings > General. Empty: the root.
    url_base: str = ""
    # true/false: whether imports are filed into the library folder. Set,
    # it wins over Settings > Maintenance (false for a read-only,
    # in-place library mount). Unset: the setting decides (on by default).
    library_organize: str | None = None
    host: str = "0.0.0.0"
    port: int = 6502
    # Addresses of reverse proxies whose X-Forwarded-For / -Proto headers
    # we believe (comma-separated, or "*" for any). Behind one, this is
    # what gives the sign-in limit the visitor's real address and marks
    # the session cookie Secure over HTTPS. A proxy in front of a Docker
    # container usually connects from the bridge gateway (172.17.0.1).
    trusted_proxies: str = "127.0.0.1"

    # Optional: full SQLAlchemy URL (e.g. postgresql+psycopg://user:pw@host/db).
    # When unset, Arcadarr uses SQLite at ``data_dir / arcadarr.db``.
    database_url: str | None = None

    # Community-indexers registry. None by default: the operator enters
    # one in Settings > Indexers, or sets ARCADARR_FEDERATION_REGISTRY_URL.
    federation_registry_url: str = ""

    @property
    def db_path(self) -> Path:
        return self.data_dir / "arcadarr.db"

    @property
    def dats_dir(self) -> Path:
        return self.data_dir / "dats"

    @property
    def indexers_dir(self) -> Path:
        return self.data_dir / "indexers"

    @property
    def covers_dir(self) -> Path:
        return self.data_dir / "covers"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"


settings = Settings()
