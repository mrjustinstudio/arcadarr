"""Runtime-mutable settings.

The store is a flat key/value bag backed by ``runtime_config``.

- ``WRITABLE_KEYS`` — only keys in this set can be written via PUT.
- ``SECRET_KEYS`` — keys whose values are masked in GET responses.

Adding a new operator-tunable key:
1. Add it here in ``WRITABLE_KEYS`` (and ``SECRET_KEYS`` if it's a secret).
2. Read it in code via ``runtime_config.get_with_fallback(key)``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import download as _download
from .. import import_lists as _import_lists
from .. import notifications as _notifications
from .. import runtime_config
from ..services import gamelist as _gamelist
from ..words import tr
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
    "library.organize",
    # "New version available" check (services/update_check.py)
    "updates.check_enabled",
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
WRITABLE_KEYS.add("server.url_base")
# Per-channel event switches (Settings > Notifications > Send on).
WRITABLE_KEYS |= {
    f"notifications.{channel}.events.{event}"
    for channel in _notifications.CHANNELS
    for event in _notifications.KNOWN_EVENTS
    if event != "test"
}
WRITABLE_KEYS |= frozenset(_gamelist.SETTINGS_KEYS)
WRITABLE_KEYS |= _import_lists.SETTINGS_KEYS
SECRET_KEYS |= _import_lists.SECRET_SETTINGS

MASK = "***"


def _keys_kept_from_a_new_address(values: dict[str, Any]) -> None:
    """422 when a connection's address changes but its saved key, token or
    password would be kept: it must never reach a new address."""
    from ..services import secret_address

    bad = secret_address.refused(values, secret_address.groups(WRITABLE_KEYS, SECRET_KEYS))
    if bad:
        raise HTTPException(
            status_code=422,
            detail=tr(
                "The address for {names} changed, so type its key or password again. "
                "Arcadarr never sends a saved one to a new address.",
                names=", ".join(secret_address.name(p) for p in bad),
            ),
        )


class TestValues(BaseModel):
    """Optional body of every Test endpoint: the form's current values,
    saved or not. A secret left as the mask means "the saved one"."""

    values: dict[str, Any] = {}


def test_overrides(payload: TestValues | None) -> dict[str, Any]:
    """The typed values a Test should use, checked like a Save would be."""
    if payload is None or not payload.values:
        return {}
    rejected = sorted(k for k in payload.values if k not in WRITABLE_KEYS)
    if rejected:
        raise HTTPException(
            status_code=400, detail=tr("Keys not in writable allowlist: {rejected}", rejected=rejected)
        )
    _keys_kept_from_a_new_address(payload.values)
    locked = set(_env_controlled())
    return {
        k: v for k, v in payload.values.items() if not (k in SECRET_KEYS and v == MASK) and k not in locked
    }


@router.get("", response_model=SettingsOut)
def get_settings() -> SettingsOut:
    values: dict[str, object | None] = {}
    for key in sorted(WRITABLE_KEYS):
        raw = runtime_config.get_with_fallback(key)
        if key in SECRET_KEYS:
            values[key] = MASK if raw not in (None, "") else None
        else:
            values[key] = raw
    env_controlled = _env_controlled()
    for key in env_controlled:
        values[key] = _env_value(key)
    return SettingsOut(values=values, env_controlled=env_controlled)


def _env_controlled() -> dict[str, str]:
    from ..services import library_dir

    out: dict[str, str] = {}
    if library_dir.organize_from_env() is not None:
        out[library_dir.ORGANIZE_KEY] = library_dir.ORGANIZE_ENV
    return out


def _env_value(key: str) -> object:
    from ..services import library_dir

    if key == library_dir.ORGANIZE_KEY:
        return "true" if library_dir.organize_from_env() else "false"
    return None


@router.put("", response_model=SettingsOut)
def put_settings(payload: SettingsPatch) -> SettingsOut:
    rejected = [k for k in payload.values if k not in WRITABLE_KEYS]
    if rejected:
        raise HTTPException(
            status_code=400,
            detail=tr("Keys not in writable allowlist: {value}", value=sorted(rejected)),
        )
    locked = {k: v for k, v in _env_controlled().items() if k in payload.values}
    if locked:
        raise HTTPException(
            status_code=400,
            detail=tr(
                "Set by the environment: {names}. Change or remove the variable instead.",
                names=", ".join(f"{k} ({v})" for k, v in sorted(locked.items())),
            ),
        )
    _keys_kept_from_a_new_address(payload.values)
    if payload.values.get("server.url_base"):
        from .. import url_base

        try:
            payload.values["server.url_base"] = url_base.normalize(payload.values["server.url_base"])
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
    changes = {}
    for key, value in payload.values.items():
        # Sentinel: clients echo back the mask string when leaving a secret
        # field untouched. We must not overwrite the real value with "***".
        if key in SECRET_KEYS and value == MASK:
            continue
        changes[key] = None if value is None or value == "" else value
    # The whole form in one transaction: all of it is saved, or none.
    from ..db import SessionLocal

    with SessionLocal() as s:
        runtime_config.write(s, changes)
        s.commit()
    return get_settings()
