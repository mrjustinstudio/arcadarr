"""Environment-driven settings.

The single knob users care about is ``ARCADARR_DATA_DIR``. Everything else
has a sensible default.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ARCADARR_",
        env_file=".env",
        extra="ignore",
    )

    data_dir: Path = Path("./data")
    library_dir: Path | None = None
    # ES-DE's downloaded_media folder, for box art of scanned games. Unset:
    # found in the library folder (services.local_media).
    media_dir: Path | None = None
    # Look up missing box art on IGDB by itself at start and after scans
    # (when there's an IGDB key). Off: only the Settings button does it.
    box_art_auto: bool = True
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
