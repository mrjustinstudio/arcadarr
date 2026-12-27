"""Seeding rules per site, like Sonarr/Radarr's per-indexer seed ratio and time.

Off by default: the download client's own settings apply. When turned on
(``download_care.seed_rules_enabled``):

* Private trackers: no limit. They seed until removed by hand, and Arcadarr
  never removes them (private trackers count a removed download against you).
* Public sites: the public goal, ``download_care.public_seed_ratio`` (default
  1.0) or ``download_care.public_seed_minutes`` (default 1440), whichever comes
  first.

Whether a site is private comes from Prowlarr's indexer list ("privacy":
public / semiPrivate / private), cached for an hour. When it can't be told,
the torrent is treated as private: seeding on is the safe side, and Arcadarr
then never deletes it either. Only qBittorrent takes per-torrent limits.
"""

from __future__ import annotations

import logging
import time

from . import knobs

log = logging.getLogger(__name__)

PUBLIC_RATIO_DEFAULT = 1.0
PUBLIC_MINUTES_DEFAULT = 1440
NO_LIMIT = -1
USE_GLOBAL = -2

_CACHE: dict = {"at": 0.0, "map": None, "ok": False}
_TTL_OK = 3600.0
_TTL_FAIL = 300.0


def rules_enabled() -> bool:
    return knobs.get_bool("download_care.seed_rules_enabled", False)


def public_ratio() -> float:
    return knobs.get_float("download_care.public_seed_ratio", PUBLIC_RATIO_DEFAULT, lo=0.0, hi=100.0)


def public_minutes() -> int:
    return knobs.get_int("download_care.public_seed_minutes", PUBLIC_MINUTES_DEFAULT, lo=0, hi=525600)


def _norm(name: str | None) -> str:
    return (name or "").strip().lower()


def clear_cache() -> None:
    _CACHE.update(at=0.0, map=None, ok=False)


def privacy_map(force: bool = False) -> dict[str, str]:
    """{lower-case indexer name: privacy} from Prowlarr, cached."""
    now = time.monotonic()
    ttl = _TTL_OK if _CACHE["ok"] else _TTL_FAIL
    if not force and _CACHE["map"] is not None and now - _CACHE["at"] < ttl:
        return _CACHE["map"]
    result: dict[str, str] = {}
    ok = False
    try:
        from ..indexers.prowlarr import ProwlarrIndexer

        idx = ProwlarrIndexer.from_config()
        if idx is not None:
            for item in idx._get("/api/v1/indexer") or []:
                name = _norm(item.get("name"))
                if name:
                    result[name] = str(item.get("privacy") or "").lower()
            ok = True
    except Exception as e:  # Prowlarr down or not configured
        log.info("seeding: could not read Prowlarr's indexer list: %s", e)
        result = _CACHE["map"] or {}
    _CACHE.update(at=now, map=result, ok=ok)
    return result


def is_private(indexer: str | None, pmap: dict[str, str] | None) -> bool | None:
    """True / False when known, None when it can't be told."""
    name = _norm(indexer)
    if not name or not pmap:
        return None
    privacy = pmap.get(name)
    if privacy is None:
        # Search results sometimes carry a suffix; try a prefix match.
        for k, v in pmap.items():
            if name.startswith(k) or k.startswith(name):
                privacy = v
                break
    if privacy is None or privacy == "":
        return None
    return privacy != "public"


def treat_as_private(private: bool | None) -> bool:
    return private is not False


def wanted_limits(private: bool | None) -> tuple[float, int, int]:
    """(ratio, seed minutes, inactive minutes) for the client."""
    if treat_as_private(private):
        return (float(NO_LIMIT), NO_LIMIT, NO_LIMIT)
    return (public_ratio(), public_minutes(), USE_GLOBAL)


def limits_match(job, private: bool | None) -> bool:
    ratio, minutes, _ = wanted_limits(private)
    if job.ratio_limit is None or job.seeding_time_limit is None:
        return True  # client didn't report limits; don't keep re-sending
    return abs(float(job.ratio_limit) - ratio) < 1e-6 and int(job.seeding_time_limit) == int(minutes)


def apply(client, info_hash: str | None, private: bool | None) -> bool:
    """Set the torrent's share limits. True when sent. Never raises."""
    if not info_hash or not hasattr(client, "set_share_limits"):
        return False
    ratio, minutes, inactive = wanted_limits(private)
    try:
        client.set_share_limits(info_hash, ratio, minutes, inactive)
        return True
    except Exception as e:
        log.warning("seeding: could not set share limits on %s: %s", info_hash[:8], e)
        return False
