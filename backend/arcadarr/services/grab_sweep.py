"""Auto-grab loop — finds eligible games, picks the best release, hands
to a download client.

The loop runner is wired in a later batch. ``pick_release`` is the
pure unit tested here — every release is filtered, scored, and the
winner is returned (or None when nothing qualifies).

Eligibility for the loop:
- ``game.monitored = True``
- No ``GRABBED`` or ``DOWNLOADING`` Grab exists for that game
- Its last failed grab, if any, is past its ``retry_after_at``
- Either no ``Edition`` exists, OR the existing Edition's quality
  score is below the profile's cutoff (upgrade path)
- Its search back-off wait is over (services.search_backoff): games
  never searched go first, then the ones searched longest ago

Cap: 5 games/sweep, 1s pacing between Prowlarr calls.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from ..indexers.prowlarr import Release

# ---------- Profile shape (duck-typed; ORM ``QualityProfile`` matches) ----------


@dataclass
class _ProfileLike:
    region_order: list[str]
    min_size_bytes: int | None
    max_size_bytes: int | None
    require_verified: bool
    cutoff: int
    reject_regex: list[str]
    prefer_regex: list[str]


# ---------- Release scoring ----------

REGION_ALIASES: dict[str, list[str]] = {
    "USA": ["USA", "US", "U", "America", "NTSC-U"],
    "Europe": ["Europe", "EUR", "EU", "PAL", "UK", "GB", "Germany", "France", "Italy", "Spain"],
    "Japan": ["Japan", "JPN", "JP", "J", "NTSC-J"],
    "World": ["World", "W"],
}

# Title markers we treat as a "verified" hint when ``require_verified``
# is set on a profile. (Real verification happens after import via dat
# files; pre-grab we can only pattern-match release names.)
VERIFIED_HINTS = ["no-intro", "redump", "verified"]

DEFAULT_NEGATIVE_TERMS = [
    r"\bbeta\b",
    r"\bdemo\b",
    r"\bproto\b",
    r"\bsample\b",
    r"\bunreleased\b",
]


def _region_score(title: str, order: Sequence[str]) -> int:
    """Region match against the profile's preference order. The first
    listed region scores 100, each subsequent slot drops by 20. A
    title with no recognised region returns 30 (so it's still
    eligible if the cutoff is low)."""
    title_lc = title.lower()
    for rank, region in enumerate(order):
        for alias in REGION_ALIASES.get(region, [region]):
            if re.search(rf"\b{re.escape(alias.lower())}\b", title_lc):
                return max(0, 100 - rank * 20)
    return 30


def _verified_in_title(title: str) -> bool:
    title_lc = title.lower()
    return any(hint in title_lc for hint in VERIFIED_HINTS)


def _matches_any(title: str, patterns: Sequence[str]) -> bool:
    for pat in patterns:
        try:
            if re.search(pat, title, re.IGNORECASE):
                return True
        except re.error:
            # Ignore malformed user-supplied patterns instead of crashing
            # the whole sweep.
            continue
    return False


def _bad_dump_in_title(title: str) -> bool:
    return bool(re.search(r"\[b\d*\]|\(Bad(?:\s*Dump)?\)", title, re.IGNORECASE))


def score_release(release: Release, profile) -> int:
    """Return an integer score; -1 means ineligible (filtered out).
    Pure function — no DB, no network, no logging."""
    title = release.title or ""

    # Hard reject: bad-dump markers always disqualify.
    if _bad_dump_in_title(title):
        return -1

    # Size guards.
    if profile.min_size_bytes is not None and release.size_bytes < profile.min_size_bytes:
        return -1
    if profile.max_size_bytes is not None and release.size_bytes > profile.max_size_bytes:
        return -1

    # Reject regex.
    if _matches_any(title, profile.reject_regex or []):
        return -1

    # Verified gate.
    title_verified = _verified_in_title(title)
    if profile.require_verified and not title_verified:
        return -1

    # Default negative terms (beta/demo/proto) — don't reject outright,
    # just penalise. Operators can override via prefer_regex.
    score = _region_score(title, profile.region_order or [])
    if _matches_any(title, DEFAULT_NEGATIVE_TERMS):
        score -= 25

    if title_verified:
        score += 15

    if _matches_any(title, profile.prefer_regex or []):
        score += 25

    # Mild bonus for healthy seeders so a same-region torrent with
    # 50 seeders beats a same-region torrent with 1.
    if release.seeders is not None:
        if release.seeders >= 25:
            score += 5
        elif release.seeders == 0:
            score -= 10

    return score


def pick_release(releases: Sequence[Release], profile) -> Release | None:
    """Return the highest-scoring release that clears the cutoff,
    or None when nothing qualifies."""
    best: tuple[int, Release] | None = None
    cutoff = profile.cutoff or 0
    for release in releases:
        s = score_release(release, profile)
        if s < 0 or s < cutoff:
            continue
        if best is None or s > best[0]:
            best = (s, release)
    return best[1] if best is not None else None


def _resolve_profile(s, game) -> object | None:
    """Return the QualityProfile that applies to ``game``. Prefers a
    profile whose ``categories`` includes the platform's category;
    falls back to the default."""
    from sqlalchemy import select

    from ..models import Platform, QualityProfile

    platform = s.get(Platform, game.platform_id)
    profiles = s.scalars(select(QualityProfile)).all()
    if not profiles:
        return None
    if platform is not None and platform.category:
        for p in profiles:
            if platform.category in (p.categories or []):
                return p
    for p in profiles:
        if p.is_default:
            return p
    return profiles[0]


def _eligible_games(s, *, cap: int, now=None, only: list[int] | None = None) -> list:
    """Games to search this sweep: monitored, on an enabled platform, no
    active grab, not waiting out a failed grab's retry time, and either
    missing or below their profile's cutoff. Of those, the ones whose
    search back-off is over, never-searched first, at most ``cap``.

    ``only`` limits the sweep to those game ids and skips the back-off:
    someone asked for these games just now."""
    from sqlalchemy import func, or_, select

    from ..models import Edition, Game, Grab, GrabStatus, Platform, QualityProfile, _utcnow
    from . import search_backoff

    now = now or _utcnow()
    active_states = (GrabStatus.GRABBED, GrabStatus.DOWNLOADING, GrabStatus.IMPORTING)
    have_active_grab = select(Grab.game_id).where(Grab.status.in_(active_states)).distinct()
    # A failed grab sets retry_after_at; the game waits until then.
    retry_later = (
        select(Grab.game_id)
        .where(Grab.status == GrabStatus.FAILED)
        .where(Grab.retry_after_at.is_not(None))
        .where(Grab.retry_after_at > now)
        .distinct()
    )

    # ``Platform.enabled`` is nullable for backward-compat: existing
    # rows have NULL which we treat as enabled.
    enabled_platform = or_(Platform.enabled.is_(True), Platform.enabled.is_(None))

    stmt = (
        select(Game)
        .join(Platform, Platform.id == Game.platform_id)
        .where(Game.monitored.is_(True))
        .where(enabled_platform)
        .where(Game.id.not_in(have_active_grab))
        .where(Game.id.not_in(retry_later))
        .order_by(Game.id)
    )
    if only is not None:
        from ..batches import chunks

        # A batch at a time ("search all" on a big library), then in id order.
        games = sorted(
            (g for part in chunks(only) for g in s.scalars(stmt.where(Game.id.in_(part))).all()),
            key=lambda g: g.id,
        )
    else:
        games = s.scalars(stmt).all()

    # Best edition score per game in one query (games with no edition
    # are missing and always wanted).
    best_score = dict(
        s.execute(
            select(Edition.game_id, func.max(func.coalesce(Edition.quality_score, 0))).group_by(
                Edition.game_id
            )
        ).all()
    )
    has_profiles = s.scalars(select(QualityProfile.id).limit(1)).first() is not None

    missing, upgrades = [], []
    for game in games:
        if game.id not in best_score:
            missing.append(game)
            continue
        if not has_profiles:
            continue
        profile = _resolve_profile(s, game)
        if profile is not None and best_score[game.id] < (profile.cutoff or 0):
            upgrades.append(game)

    # A library folder that can't be reached starts no downloads: not for
    # games whose files are in it (they aren't missing, just unreachable),
    # nor for games whose new files would go there.
    from . import library_folders

    folders = library_folders.state(s)
    if folders.offline_ids:

        def reachable(game) -> bool:
            if library_folders.target_for(s, game).id in folders.offline_ids:
                return False
            return not any(folders.offline_path(e.file_path) for e in game.editions)

        missing = [g for g in missing if reachable(g)]
        upgrades = [g for g in upgrades if reachable(g)]

    if only is not None:
        return (missing + upgrades)[:cap]

    # Missing games keep priority over upgrades, as before.
    picked = search_backoff.pick_due(missing, cap, now)
    if len(picked) < cap:
        picked += search_backoff.pick_due(upgrades, cap - len(picked), now)
    return picked


def run_grab_sweep(*, cap: int = 5, pacing_seconds: float = 1.0, game_ids: list[int] | None = None) -> dict:
    """One-shot sweep. Returns a summary dict suitable for record_run.

    For each eligible game: search across configured indexers, pick the
    best release for the game's quality profile, hand the magnet to the
    active download client, record a Grab, mark the Game GRABBING.

    ``game_ids`` searches just those games now (still only if they're
    eligible), ignoring their search back-off.
    """
    import time as _time

    from .. import download
    from ..db import SessionLocal
    from ..indexers import categories_for
    from ..models import GameStatus, Grab, GrabStatus, Platform
    from . import events as events_bus
    from . import indexer_registry

    summary = {"considered": 0, "grabbed": 0, "no_release": 0, "skipped_no_client": 0}

    from ..models import _utcnow
    from . import blocklist, search_backoff

    client = download.get_active_client()
    sweep_now = _utcnow()

    with SessionLocal() as s:
        games = _eligible_games(s, cap=cap, now=sweep_now, only=game_ids)
        summary["considered"] = len(games)

        for i, game in enumerate(games):
            if i > 0:
                _time.sleep(pacing_seconds)

            profile = _resolve_profile(s, game)
            if profile is None:
                continue
            platform = s.get(Platform, game.platform_id)
            cats = categories_for(platform.slug if platform else None)

            # Nothing held while the indexers answer: a write left open
            # here (the last game's search stamps, flushed by the queries
            # above) kept every other write in the app waiting on a slow or
            # unreachable Prowlarr, and after SQLite's wait they failed with
            # "database is locked" (Schemathesis, Dec 30).
            s.commit()
            search_failed = False
            try:
                releases = indexer_registry.search_all(
                    game.title,
                    categories=cats,
                    platform_slug=platform.slug if platform else None,
                )
            except Exception:
                releases = []
                search_failed = True

            # Releases that were refused or failed before don't get picked again.
            skip = blocklist.skip_titles(s, game.id, sweep_now)
            if skip:
                releases = [r for r in releases if r.title not in skip]

            chosen = pick_release(releases, profile)
            # A failed search only stamps the time; an empty one is a miss.
            search_backoff.record(game, None if search_failed else chosen is not None, sweep_now)
            if chosen is None:
                summary["no_release"] += 1
                continue

            if client is None:
                summary["skipped_no_client"] += 1
                continue

            s.commit()  # the same, while the download client answers
            try:
                info_hash = client.add(chosen.download_url)
            except Exception as exc:
                from datetime import timedelta

                from .. import runtime_config
                from ..models import _utcnow as _now
                from . import digest
                from . import notifications as _notify

                _notify.emit(
                    "grab_failed",
                    title=game.title,
                    reason=f"{client.name}: {exc}",
                )
                digest.record_grab_failed(
                    title=game.title,
                    reason=f"{client.name}: {exc}",
                )
                base_delay = int(
                    runtime_config.get_with_fallback(
                        "grab.retry.base_delay_seconds",
                        600,
                    )
                    or 600
                )
                retry_after = _now() + timedelta(seconds=base_delay)
                # A refused release goes on the blocklist, so the next try
                # picks another one. A grab limit isn't the release's fault.
                if not blocklist.is_limit_error(str(exc)):
                    blocklist.add(s, game.id, chosen.title, chosen.indexer, str(exc))
                s.add(
                    Grab(
                        game_id=game.id,
                        indexer_name=chosen.indexer,
                        release_title=chosen.title,
                        release_url=chosen.download_url,
                        size_bytes=chosen.size_bytes,
                        seeders=chosen.seeders,
                        status=GrabStatus.FAILED,
                        failure_reason=str(exc)[:500],
                        retry_count=1,
                        retry_after_at=retry_after,
                    )
                )
                continue

            grab = Grab(
                game_id=game.id,
                indexer_name=chosen.indexer,
                release_title=chosen.title,
                release_url=chosen.download_url,
                info_hash=info_hash or chosen.info_hash,
                size_bytes=chosen.size_bytes,
                seeders=chosen.seeders,
                status=GrabStatus.GRABBED,
            )
            s.add(grab)
            game.status = GameStatus.GRABBING
            summary["grabbed"] += 1
            events_bus.publish(
                "grab_recorded",
                game_id=game.id,
                title=game.title,
                indexer=chosen.indexer,
            )
            from . import notifications as _notify_grab

            _notify_grab.emit(
                "grabbed",
                title=game.title,
                platform=platform.slug if platform else None,
                release=chosen.title,
                indexer=chosen.indexer,
                size_bytes=chosen.size_bytes,
                client=client.name,
            )

        s.commit()

    if summary["grabbed"]:
        events_bus.publish("library_changed", reason="grab_sweep")
    return summary


async def grab_sweep_loop() -> None:
    """Background loop: sleep, check enabled flag, run sweep, record run."""
    import asyncio
    import time as _time

    from . import intervals, loop_status

    while True:
        try:
            if intervals.is_enabled("grab_sweep"):
                started = _time.time()
                summary = await asyncio.to_thread(run_grab_sweep)
                loop_status.record_run(
                    "grab_sweep",
                    started_at=started,
                    ok=True,
                    message=f"grabbed {summary['grabbed']} of {summary['considered']}",
                    detail=summary,
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            loop_status.record_run(
                "grab_sweep",
                ok=False,
                message=str(e),
            )
        delay = intervals.get_interval("grab_sweep")
        loop_status.schedule_next("grab_sweep", _time.time() + delay)
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
