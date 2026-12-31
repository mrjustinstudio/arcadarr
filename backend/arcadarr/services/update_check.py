""" "New version available": a once-a-day look at the latest GitHub release.

One anonymous GET to ``RELEASES_URL`` a day, with nothing about this
install in it (no key, no version, no identifiers; GitHub requires a
User-Agent, so it's the bare word "Arcadarr"). ``/releases/latest`` never
returns pre-releases; a tag with a hyphen is ignored anyway, so a
pre-release is never offered. Offline or rate-limited: the check fails
quietly and keeps the last answer.

System > Updates lists the recent releases with their notes. That list is
fetched only when someone opens the page (``releases()``), at most once
every few hours, with the same anonymous request; with the check off it
isn't fetched at all.

Settings: ``updates.check_enabled`` (on unless set to false). What the last
check found is kept in ``updates.latest_tag`` / ``updates.latest_url`` /
``updates.checked_at`` so a restart doesn't forget it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import UTC, datetime

import httpx

from .. import __version__, outside_json, runtime_config
from . import reach

log = logging.getLogger(__name__)

RELEASES_URL = "https://api.github.com/repos/mrjustinstudio/arcadarr/releases/latest"
RELEASES_LIST_URL = "https://api.github.com/repos/mrjustinstudio/arcadarr/releases?per_page=30"
RELEASES_PAGE_URL = "https://github.com/mrjustinstudio/arcadarr/releases"
ENABLED_KEY = "updates.check_enabled"
LATEST_TAG_KEY = "updates.latest_tag"
LATEST_URL_KEY = "updates.latest_url"
CHECKED_AT_KEY = "updates.checked_at"
NOTIFIED_TAG_KEY = "updates.notified_tag"
RELEASES_KEY = "updates.releases"
RELEASES_AT_KEY = "updates.releases_checked_at"

# How long the fetched release notes are used before asking again.
RELEASES_MAX_AGE_SECONDS = 6 * 3600
MAX_RELEASES = 30
MAX_NOTES_CHARS = 20_000

INTERVAL_SECONDS = 24 * 3600
# The first check waits a while after start, so a restart loop never turns
# into a burst of requests (and a test run never makes one).
FIRST_CHECK_DELAY_SECONDS = 10 * 60


def is_enabled() -> bool:
    raw = runtime_config.get_with_fallback(ENABLED_KEY, None)
    if raw is None or str(raw).strip() == "":
        return True
    return str(raw).strip().lower() not in ("0", "false", "no", "off")


def _parse(version: str | None) -> tuple[tuple[int, ...], bool] | None:
    """(numbers, is_final) for "v1.2.3" / "1.2.3-rc1"; None if unreadable.
    A final release sorts after its own pre-releases."""
    if not version:
        return None
    m = re.match(r"^v?(\d+(?:\.\d+)*)(-.+)?$", version.strip())
    if not m:
        return None
    nums = tuple(int(x) for x in m.group(1).split("."))
    nums = nums + (0,) * (3 - len(nums)) if len(nums) < 3 else nums
    return nums, m.group(2) is None


def is_newer(latest: str | None, current: str = __version__) -> bool:
    a, b = _parse(latest), _parse(current)
    if a is None or b is None:
        return False
    return a > b


def _store(tag: str, url: str) -> None:
    runtime_config.set_value(LATEST_TAG_KEY, tag)
    runtime_config.set_value(LATEST_URL_KEY, url)


def check_now(client: httpx.Client | None = None) -> dict:
    """Ask GitHub once. Never raises; returns ``state()``."""
    if not is_enabled():
        return state()
    try:
        own = client is None
        h = client or httpx.Client(timeout=10.0)
        try:
            res = h.get(
                RELEASES_URL,
                headers={"Accept": "application/vnd.github+json", "User-Agent": "Arcadarr"},
            )
        finally:
            if own:
                h.close()
        runtime_config.set_value(CHECKED_AT_KEY, datetime.now(UTC).isoformat())
        if res.status_code == 404:
            # No full release yet.
            _store("", "")
            return state()
        res.raise_for_status()
        data = outside_json.of(res)
        tag = str(data.get("tag_name") or "")
        if data.get("prerelease") or data.get("draft") or "-" in tag or _parse(tag) is None:
            return state()
        _store(tag, str(data.get("html_url") or ""))
    except (*reach.SEND_ERRORS, ValueError) as exc:
        log.debug("update check failed: %s", exc)
    return state()


def state() -> dict:
    latest = runtime_config.get_with_fallback(LATEST_TAG_KEY, None) or None
    return {
        "enabled": is_enabled(),
        "current": __version__,
        "latest": latest,
        "update_available": bool(is_enabled() and latest and is_newer(latest)),
        "url": runtime_config.get_with_fallback(LATEST_URL_KEY, None) or None,
        "checked_at": runtime_config.get_with_fallback(CHECKED_AT_KEY, None) or None,
    }


def _notify_once(st: dict) -> None:
    """The "update available" notification, once per new version."""
    if not st["update_available"]:
        return
    if runtime_config.get_with_fallback(NOTIFIED_TAG_KEY, None) == st["latest"]:
        return
    runtime_config.set_value(NOTIFIED_TAG_KEY, st["latest"])
    from . import notifications

    notifications.emit(
        "update_available",
        title=f"Arcadarr {st['latest'].lstrip('v')} is available",
        current=st["current"],
        latest=st["latest"],
        url=st["url"] or "",
    )


def _stored_releases() -> list[dict]:
    raw = runtime_config.get_with_fallback(RELEASES_KEY, None)
    if not raw:
        return []
    try:
        data = outside_json.loads(raw)
    except (TypeError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _fresh_enough() -> bool:
    raw = runtime_config.get_with_fallback(RELEASES_AT_KEY, None)
    if not raw:
        return False
    try:
        at = datetime.fromisoformat(str(raw))
    except ValueError:
        return False
    return (datetime.now(UTC) - at).total_seconds() < RELEASES_MAX_AGE_SECONDS


def _with_newer(items: list[dict]) -> list[dict]:
    """Mark each release newer than this install (a beta counts as older
    than its own final release)."""
    return [{**r, "newer": is_newer(r.get("tag"), __version__)} for r in items]


def _clean_release(item: dict) -> dict | None:
    tag = str(item.get("tag_name") or "")
    if item.get("prerelease") or item.get("draft") or "-" in tag or _parse(tag) is None:
        return None
    return {
        "version": tag.lstrip("v"),
        "tag": tag,
        "name": str(item.get("name") or tag),
        "published_at": item.get("published_at"),
        "notes": str(item.get("body") or "")[:MAX_NOTES_CHARS],
        "url": str(item.get("html_url") or ""),
    }


def releases(client: httpx.Client | None = None, *, force: bool = False) -> dict:
    """The recent full releases, newest first, with their notes, for
    System > Updates. Never raises: offline, it answers with what it last
    fetched and ``"error": True``."""
    out = {
        "enabled": is_enabled(),
        "current": __version__,
        "releases_url": RELEASES_PAGE_URL,
        "error": False,
    }
    if not is_enabled() or (_fresh_enough() and not force):
        return {**out, "releases": _with_newer(_stored_releases())}
    try:
        own = client is None
        h = client or httpx.Client(timeout=10.0)
        try:
            res = h.get(
                RELEASES_LIST_URL,
                headers={"Accept": "application/vnd.github+json", "User-Agent": "Arcadarr"},
            )
        finally:
            if own:
                h.close()
        if res.status_code == 404:
            items: list = []
        else:
            res.raise_for_status()
            items = outside_json.of(res)
            if not isinstance(items, list):
                raise ValueError("not a list")
        cleaned = [r for r in (_clean_release(i) for i in items if isinstance(i, dict)) if r]
        cleaned.sort(key=lambda r: _parse(r["tag"])[0], reverse=True)
        cleaned = cleaned[:MAX_RELEASES]
        runtime_config.set_value(RELEASES_KEY, json.dumps(cleaned))
        runtime_config.set_value(RELEASES_AT_KEY, datetime.now(UTC).isoformat())
        return {**out, "releases": _with_newer(cleaned)}
    except (*reach.SEND_ERRORS, ValueError) as exc:
        log.debug("release notes fetch failed: %s", exc)
        return {**out, "releases": _with_newer(_stored_releases()), "error": True}


async def update_check_loop() -> None:
    from . import loop_status

    loop_status.schedule_next("update_check", time.time() + FIRST_CHECK_DELAY_SECONDS)
    await asyncio.sleep(FIRST_CHECK_DELAY_SECONDS)
    while True:
        if is_enabled():
            started = time.time()
            try:
                st = await asyncio.to_thread(check_now)
                _notify_once(st)
                loop_status.record_run(
                    "update_check",
                    started_at=started,
                    ok=True,
                    message=(
                        f"{st['latest']} available"
                        if st["update_available"]
                        else f"up to date ({st['current']})"
                    ),
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # pragma: no cover - check_now doesn't raise
                loop_status.record_run("update_check", ok=False, message=str(exc))
        loop_status.schedule_next("update_check", time.time() + INTERVAL_SECONDS)
        await asyncio.sleep(INTERVAL_SECONDS)
