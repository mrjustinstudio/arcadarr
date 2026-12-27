"""Runtime-mutable settings.

The store is a flat key/value bag backed by ``runtime_config``.

- ``WRITABLE_KEYS`` — only keys in this set can be written via PUT.
- ``SECRET_KEYS`` — keys whose values are masked in GET responses.

Adding a new operator-tunable key:
1. Add it here in ``WRITABLE_KEYS`` (and ``SECRET_KEYS`` if it's a secret).
2. Read it in code via ``runtime_config.get_with_fallback(key)``.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import download as _download
from .. import import_lists as _import_lists
from .. import notifications as _notifications
from .. import runtime_config
from ..services import gamelist as _gamelist
from .schemas import SettingsOut, SettingsPatch

router = APIRouter(prefix="/api/settings", tags=["settings"])

WRITABLE_KEYS: set[str] = {
    # Metadata
    "metadata.igdb.client_id",
    "metadata.igdb.client_secret",
    "metadata.thegamesdb.api_key",
    "metadata.mobygames.api_key",
    "metadata.screenscraper.dev_id",
    "metadata.screenscraper.dev_password",
    "metadata.screenscraper.user",
    "metadata.screenscraper.password",
    # Indexers
    "indexers.prowlarr.url",
    "indexers.prowlarr.api_key",
    # Download clients
    "download_clients.primary",
    "download_clients.remote_path_mappings",
    "download_care.stalled_hours",
    "download_care.remove_completed_public",
    "download_care.seed_rules_enabled",
    "download_care.public_seed_ratio",
    "download_care.public_seed_minutes",
    "download_clients.qbittorrent.url",
    "download_clients.qbittorrent.username",
    "download_clients.qbittorrent.password",
    "download_clients.deluge.url",
    "download_clients.deluge.password",
    "download_clients.transmission.url",
    "download_clients.transmission.username",
    "download_clients.transmission.password",
    "download_clients.sabnzbd.url",
    "download_clients.sabnzbd.api_key",
    # Loops
    "loops.queue_watcher.enabled",
    "loops.grab_sweep.enabled",
    "loops.discovery.enabled",
    "loops.rescan.enabled",
    "loops.backup.enabled",
    "loops.library_audit.enabled",
    "loops.digest.enabled",
    "loops.dat_fetcher.enabled",
    "loops.import_lists.enabled",
    # Backup encryption + off-host
    "security.backup_passphrase",
    "security.backup_webhook_url",
    "security.backup_webhook_auth_header",
    # Grab retry policy
    "grab.retry.max_attempts",
    "grab.retry.base_delay_seconds",
    "grab.search_backoff_max_hours",
    "grab.retry.blacklist_regex",
    # Notifications
    "notifications.discord.webhook_url",
    "notifications.ntfy.topic_url",
    "notifications.ntfy.token",
    "notifications.pushover.app_token",
    "notifications.pushover.user_key",
    "notifications.slack.webhook_url",
    "notifications.webhook.url",
    "notifications.webhook.auth_header",
    "notifications.smtp.host",
    "notifications.smtp.port",
    "notifications.smtp.username",
    "notifications.smtp.password",
    "notifications.smtp.from_addr",
    "notifications.smtp.to_addr",
    "notifications.smtp.use_starttls",
    # Library
    "library.root",
    "library.template",
    "library.recycle_bin",
    # Quality / verification
    "quality.require_verified",
    # Schedules — keys read by services.intervals
    "schedules.queue_watcher",
    "schedules.grab_sweep",
    "schedules.discovery",
    "schedules.rescan",
    "schedules.import_lists",
    # RetroAchievements integration
    "retroachievements.enabled",
    "retroachievements.username",
    "retroachievements.api_key",
    # Federated indexer registry
    "federation.registry_url",
    # Post-import trigger file (Steam ROM Manager / EmuDeck / generic
    # watchers). Path is absolute or relative to ARCADARR_DATA_DIR.
    "post_import.trigger_file_path",
}

SECRET_KEYS: set[str] = {
    "metadata.igdb.client_secret",
    "metadata.thegamesdb.api_key",
    "metadata.mobygames.api_key",
    "metadata.screenscraper.dev_password",
    "metadata.screenscraper.password",
    "indexers.prowlarr.api_key",
    "download_clients.qbittorrent.password",
    "download_clients.deluge.password",
    "download_clients.transmission.password",
    "download_clients.sabnzbd.api_key",
    "notifications.discord.webhook_url",
    "notifications.ntfy.token",
    "notifications.pushover.app_token",
    "notifications.pushover.user_key",
    "notifications.slack.webhook_url",
    "notifications.webhook.url",
    "notifications.webhook.auth_header",
    "notifications.smtp.password",
    "security.backup_passphrase",
    "security.backup_webhook_auth_header",
    "metadata.igdb.token",  # transient OAuth token; never expose
    "security.session_secret",  # never expose the cookie HMAC secret
    "retroachievements.api_key",
}

# Newer download clients declare their own keys (download/<client>.py).
WRITABLE_KEYS |= _download.SETTINGS_KEYS
SECRET_KEYS |= _download.SECRET_SETTINGS
# ... and so do the newer notification channels (notifications/<channel>.py).
WRITABLE_KEYS |= _notifications.SETTINGS_KEYS
SECRET_KEYS |= _notifications.SECRET_SETTINGS
WRITABLE_KEYS |= frozenset(_gamelist.SETTINGS_KEYS)
WRITABLE_KEYS |= _import_lists.SETTINGS_KEYS
SECRET_KEYS |= _import_lists.SECRET_SETTINGS

MASK = "***"


@router.get("", response_model=SettingsOut)
def get_settings() -> SettingsOut:
    values: dict[str, object | None] = {}
    for key in sorted(WRITABLE_KEYS):
        raw = runtime_config.get_with_fallback(key)
        if key in SECRET_KEYS:
            values[key] = MASK if raw not in (None, "") else None
        else:
            values[key] = raw
    return SettingsOut(values=values)


@router.put("", response_model=SettingsOut)
def put_settings(payload: SettingsPatch) -> SettingsOut:
    rejected = [k for k in payload.values if k not in WRITABLE_KEYS]
    if rejected:
        raise HTTPException(
            status_code=400,
            detail=f"Keys not in writable allowlist: {sorted(rejected)}",
        )
    for key, value in payload.values.items():
        # Sentinel: clients echo back the mask string when leaving a secret
        # field untouched. We must not overwrite the real value with "***".
        if key in SECRET_KEYS and value == MASK:
            continue
        if value is None or value == "":
            runtime_config.delete(key)
        else:
            runtime_config.set_value(key, value)
    return get_settings()
