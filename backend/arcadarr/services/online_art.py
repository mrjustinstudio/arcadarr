"""Box art from IGDB for games that have none.

ES-DE's media folder covers most of the library (``local_media``). What it
missed is mostly computer games: C64, Atari 8-bit, ZX Spectrum, Apple II,
DOS and Amiga. With an IGDB key in Settings > Metadata, this reads IGDB's
list of games for each system that has games without art, matches it to the
library by name (``name_match``) and saves the covers of those that match.
Covers go to the covers folder and are served like any other.

Reading the whole list takes a few requests per system (500 games each).
The first version asked IGDB for 10 games at a time instead, with ``search``
inside a multi-query, and IGDB answered "nothing" for all 20,082 games; its
manual never shows ``search`` there. A run that finds nothing for a whole
system or a large batch now says so, and leaves those games to be tried
again.

Each game is looked up once. Later runs skip it unless asked to try them
all again, or the matching rules have changed (``name_match.MATCH_VERSION``).
Then the covers found here before are compared again too, and one the new
rules wouldn't give goes away. Any other cover is never touched: one from
ES-DE's folder, an uploaded one, or one that came with a game's metadata.
"""

from __future__ import annotations

import csv
import io
import logging
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import bindparam, func, select, update

from .. import runtime_config
from ..config import settings
from ..db import SessionLocal
from ..metadata.igdb import IGDB_PLATFORMS, IGDBProvider
from ..models import Edition, Game, Platform, PlatformCategory
from ..words import tr
from . import covers, local_media, name_match, reach

log = logging.getLogger(__name__)

FIELDS = "name,alternative_names.name,cover.image_id,first_release_date"
# Make the matching better, but a reading works without them: IGDB refuses a
# whole question when it no longer knows one field in it.
MORE_FIELDS = "game_localizations.name,version_parent,parent_game,release_dates.date,release_dates.platform"
WINNER_FIELDS = "total_rating_count,game_type,game_status"  # between games with one name
COVERS = "https://images.igdb.com/igdb/image/upload/t_cover_big/"
COVER_URL = COVERS + "{}.jpg"
READ_TIMEOUT = 60.0  # seconds; a page of 500 games takes longer than one game
DOWNLOADS = 4  # pictures at a time
SAVE_EVERY = 40  # games
LARGE = 100  # this many games with nothing found isn't believable
VERSION_KEY = "box_art.match_version"
REPORT_NAME = "box-art-{}.csv"
REPORTS_KEPT = 5

NO_COVER = "no cover on IGDB"
NOT_FOUND = "not found"
REMOVED = "cover removed"
CHANGED = "cover changed"
# Instead of when a game was looked up: its cover was found here with older
# rules and has to be compared again.
COMPARE = datetime(1970, 1, 1)


class NotReady(Exception):
    """No IGDB key in Settings."""


_lock = threading.Lock()
_rules_lock = threading.Lock()  # startup and a button press can come at once
_state: dict[str, Any] = {
    "running": False,
    "stage": None,
    "checked": 0,
    "total": 0,
    "found": 0,
    "started_at": None,
    "finished_at": None,
    "working": False,  # some system's names did match
    "warning": None,
    "error": None,
}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _no_art(game=Game) -> tuple:
    return game.local_cover_path.is_(None), game.cover_url.is_(None)


def counts() -> dict[str, int]:
    """``missing``: games with no box art. ``screenshots``: how many of them
    show a screenshot instead. ``unchecked``: those not yet looked up on
    IGDB."""
    with SessionLocal() as s:
        no_art = select(func.count(Game.id)).where(*_no_art())
        missing = s.scalar(no_art) or 0
        screenshots = s.scalar(no_art.where(Game.screenshot_path.is_not(None))) or 0
        unchecked = s.scalar(no_art.where(Game.online_art_checked_at.is_(None))) or 0
    return {"missing": missing, "screenshots": screenshots, "unchecked": unchecked}


def status() -> dict[str, Any]:
    out = dict(_state)
    out["ready"] = IGDBProvider.from_config() is not None
    out.update(counts())
    return out


def _compare_again() -> int:
    """Mark the covers found here to be compared with the rules of now. Only
    a game this looked up has the time of that, and one that got its cover
    from IGDB by way of its metadata has an IGDB id."""
    with SessionLocal() as s:
        n = s.execute(
            update(Game)
            .where(
                Game.online_art_checked_at.is_not(None),
                Game.cover_url.startswith(COVERS, autoescape=True),
                Game.local_cover_path.is_(None),
                Game.igdb_id.is_(None),
            )
            .values(online_art_checked_at=COMPARE)
        ).rowcount
        s.commit()
    return n


def _look_again() -> int:
    """Make every game without art count as not looked up yet. A run that's
    stopped halfway then goes on where it was."""
    with SessionLocal() as s:
        n = s.execute(
            update(Game)
            .where(*_no_art(), Game.online_art_checked_at.is_not(None))
            .values(online_art_checked_at=None)
        ).rowcount
        s.commit()
    return n


def look_again_if_rules_changed() -> None:
    """Games looked up with older matching rules get another try, and their
    covers are compared again."""
    with _rules_lock:
        if runtime_config.get_with_fallback(VERSION_KEY) == str(name_match.MATCH_VERSION):  # kept as text
            return
        n, old = _look_again(), _compare_again()
        runtime_config.set_value(VERSION_KEY, name_match.MATCH_VERSION)
    if n or old:
        log.info(
            "Box art: the matching has changed, so %d games will be looked up on IGDB again "
            "and the %d covers found before compared again",
            n,
            old,
        )


# ---- one system ----


class _System:
    """A system with games to look up (``waiting``) or covers to compare
    again (``covers``: the game's id and its cover's address)."""

    def __init__(
        self,
        pid: int,
        name: str,
        category: str | None,
        igdb: tuple[int, ...],
        waiting: set[int],
        covers: dict[int, str],
    ):
        self.pid, self.name, self.igdb, self.waiting, self.covers = pid, name, igdb, waiting, covers
        self.computer = category in (PlatformCategory.COMPUTER.value, PlatformCategory.PC.value)


def _systems(s) -> list[_System]:
    """Systems that IGDB has and that have something to do, most first."""
    waiting: dict[int, set[int]] = defaultdict(set)
    for gid, pid in s.execute(
        select(Game.id, Game.platform_id).where(*_no_art(), Game.online_art_checked_at.is_(None))
    ):
        waiting[pid].add(gid)
    compare: dict[int, dict[int, str]] = defaultdict(dict)
    for gid, pid, url in s.execute(
        select(Game.id, Game.platform_id, Game.cover_url).where(
            Game.online_art_checked_at == COMPARE, Game.cover_url.is_not(None)
        )
    ):
        compare[pid][gid] = url
    out = []
    for p in s.scalars(select(Platform).where(Platform.id.in_({*waiting, *compare}))):
        ids = (p.igdb_id,) if p.igdb_id else IGDB_PLATFORMS.get(p.slug)
        if ids:
            out.append(_System(p.id, p.name, p.category, ids, waiting[p.id], compare[p.id]))
    return sorted(out, key=lambda x: (-len(x.waiting), x.name))


def _library(system: _System) -> list[name_match.Ours]:
    """Every game of the system, with the year its files' names give."""
    with SessionLocal() as s:
        games = s.execute(select(Game.id, Game.title).where(Game.platform_id == system.pid)).all()
        paths: dict[int, list[str]] = defaultdict(list)
        for gid, path in s.execute(
            select(Edition.game_id, Edition.file_path)
            .join(Game, Game.id == Edition.game_id)
            .where(Game.platform_id == system.pid)
        ):
            paths[gid].append(path.replace("\\", "/").rsplit("/", 1)[-1])
    return [name_match.Ours(gid, title, name_match.file_year(paths[gid])) for gid, title in games]


def _read(provider: IGDBProvider, system: _System) -> tuple[list[dict], bool]:
    """IGDB's whole list for one system, and whether every field came along."""
    where = f"platforms = ({','.join(str(i) for i in system.igdb)})"
    for more in (f",{MORE_FIELDS},{WINNER_FIELDS}", f",{MORE_FIELDS}"):
        try:
            rows = [r for page in provider.every("/games", FIELDS + more, where) for r in page]
            return rows, WINNER_FIELDS in more
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 400 or e.request.url.host != "api.igdb.com":
                raise
            log.warning(
                "Box art: IGDB refused some fields, so matching goes on without them: %s",
                e.response.text[:300],
            )
    return [r for page in provider.every("/games", FIELDS, where) for r in page], False


def _save(found: dict[int, str | None], now: datetime) -> None:
    """Mark games as looked up, with the address of their cover if they got
    one. A game that got art some other way meanwhile keeps that."""
    table = Game.__table__
    stmt = (
        update(table)
        .where(table.c.id == bindparam("game"), *_no_art(table.c))
        .values(cover_url=bindparam("url"), online_art_checked_at=now)
    )
    with SessionLocal() as s:
        rows = [{"game": gid, "url": url} for gid, url in found.items()]
        for i in range(0, len(rows), 500):
            s.execute(stmt, rows[i : i + 500])
        s.commit()


def _keep(ids: list[int], now: datetime) -> None:
    """Covers found here that the rules of now still give."""
    with SessionLocal() as s:
        for i in range(0, len(ids), 500):
            s.execute(
                update(Game)
                .where(Game.id.in_(ids[i : i + 500]), Game.online_art_checked_at == COMPARE)
                .values(online_art_checked_at=now)
            )
        s.commit()


def _set_cover(game_id: int, old: str, new: str | None, now: datetime) -> bool:
    """Put ``new`` (or nothing) in the place of a cover found here before.
    False when the game got another one meanwhile; that one stays."""
    with SessionLocal() as s:
        n = s.execute(
            update(Game)
            .where(
                Game.id == game_id,
                Game.cover_url == old,
                Game.local_cover_path.is_(None),
                Game.igdb_id.is_(None),
            )
            .values(cover_url=new, online_art_checked_at=now)
        ).rowcount
        s.commit()
    return n == 1


def _compare(system: _System, rows: list[dict], result: name_match.Result, titles: dict[int, str], report):
    """The covers found here with older rules: keep those the rules still
    give, take the others away."""
    of_image = {i: r for r in rows if (i := name_match.image(r))}
    removed = changed = 0
    kept: list[int] = []
    for gid, old in sorted(system.covers.items(), key=lambda kv: titles.get(kv[0], "").lower()):
        m = result.matches.get(gid)
        was = of_image.get(old.removeprefix(COVERS).removesuffix(".jpg"))
        new = COVER_URL.format(m.image) if m and m.image else None
        if new is None and was is None:
            new = old  # IGDB has another picture for it now, or none
        if new == old:
            kept.append(gid)
            continue
        if new is None:
            if not _set_cover(gid, old, None, _now()):
                continue
            covers.remove_cover(gid)
            removed += 1
            how = REMOVED
        else:
            # Tried again next run when it doesn't download.
            if covers.download_cover(gid, new) is None or not _set_cover(gid, old, new, _now()):
                continue
            changed += 1
            how = CHANGED
        row = m.row if m else was or {}
        report([system.name, gid, titles.get(gid, ""), how, row.get("name", ""), row.get("id", "")])
    _keep(kept, _now())
    log.info(
        "Box art: %s: compared %d covers found before: %d removed, %d changed",
        system.name,
        len(system.covers),
        removed,
        changed,
    )


def _do_system(provider: IGDBProvider, system: _System, pool: ThreadPoolExecutor, report) -> str | None:
    """Find covers for one system's games. Returns what's odd about the
    answer, if anything; those games aren't marked as looked up."""
    rows, whole = _read(provider, system)
    if not rows:
        _state["checked"] += len(system.waiting)
        return f"IGDB gave no games at all for {system.name}."
    library = _library(system)
    result = name_match.match(library, rows, system.igdb, computer=system.computer)
    pictures: list[tuple[int, str]] = []
    nothing: dict[int, str | None] = {}
    for g in sorted((g for g in library if g.id in system.waiting), key=lambda g: g.title.lower()):
        m = result.matches.get(g.id)
        if m and m.image:
            pictures.append((g.id, COVER_URL.format(m.image)))
            how = m.how
        else:
            nothing[g.id] = None
            how = NO_COVER if m else name_match.UNCLEAR if g.id in result.unclear else NOT_FOUND
            if g.id in result.vague:
                how = name_match.VAGUE
        row = m.row if m else result.vague.get(g.id, {})
        report([system.name, g.id, g.title, how, row.get("name", ""), row.get("id", "")])

    _state["checked"] += len(nothing)
    # Judged by the whole library: the games still waiting may all be ones
    # IGDB doesn't have.
    any_cover = any(m.image for m in result.matches.values())
    if len(library) >= LARGE and not any_cover:
        return f"None of {system.name}'s {len(library):,} games matched IGDB's {len(rows):,}."
    _state["working"] |= any_cover
    if system.covers and whole:  # with less to go by, good covers would go too
        _compare(system, rows, result, {g.id: g.title for g in library}, report)
    _save(nothing, _now())
    failed = 0
    for i in range(0, len(pictures), SAVE_EVERY):
        some = pictures[i : i + SAVE_EVERY]
        saved = list(pool.map(lambda kv: covers.download_cover(*kv), some))
        # A picture that didn't download is tried again next run.
        good = {gid: url for (gid, url), path in zip(some, saved, strict=True) if path is not None}
        _save(good, _now())
        failed += len(some) - len(good)
        _state["checked"] += len(some)
        _state["found"] += len(good)
    if system.waiting:
        log.info(
            "Box art: %s: covers for %d of %d games (IGDB lists %d)",
            system.name,
            len(pictures) - failed,
            len(system.waiting),
            len(rows),
        )
    if failed:
        return f"{failed:,} of {system.name}'s pictures didn't download; the next run tries them again."
    return None


# ---- the run ----


class _Report:
    """What every game was matched to, as a CSV file in the data folder, so
    wrong matches are easy to find."""

    def __init__(self) -> None:
        self._text = io.StringIO()
        self._rows = csv.writer(self._text)
        self(["System", "Game id", "Title", "Result", "IGDB name", "IGDB id"])

    def __call__(self, row: list) -> None:
        self._rows.writerow(row)

    def write(self) -> None:
        folder = settings.data_dir / "reports"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / REPORT_NAME.format(datetime.now().strftime("%Y%m%d-%H%M%S"))
            path.write_text(self._text.getvalue(), encoding="utf-8-sig", newline="")
            for old in sorted(folder.glob(REPORT_NAME.format("*")))[:-REPORTS_KEPT]:
                old.unlink(missing_ok=True)
            log.info("Box art: the list of matches is in %s", path)
        except OSError as e:
            log.warning("Box art: couldn't write the list of matches: %s", e)


def _problem(e: httpx.HTTPStatusError) -> str:
    code = e.response.status_code
    if code in (401, 403) or e.request.url.host == "id.twitch.tv":
        return "IGDB didn't accept the key. Check the Client ID and Client secret."
    return f"IGDB answered {code}. Try again later."


def run(retry: bool = False, provider: IGDBProvider | None = None) -> dict[str, Any]:
    """Look up every game without art (only those not looked up before,
    unless ``retry``). Blocks; see :func:`start` for the background form."""
    provider = provider or IGDBProvider.from_config()
    if provider is None:
        _state["running"] = False
        raise NotReady(tr("Add an IGDB Client ID and Client secret in Settings > Metadata first."))
    if not _lock.acquire(blocking=False):
        return dict(_state)
    report = _Report()
    try:
        _state.update(
            running=True,
            stage=None,
            checked=0,
            found=0,
            total=0,
            working=False,
            warning=None,
            error=None,
            started_at=_now().isoformat(),
            finished_at=None,
        )
        look_again_if_rules_changed()
        if retry:
            _look_again()
        provider._timeout = max(provider._timeout, READ_TIMEOUT)
        with SessionLocal() as s:
            systems = _systems(s)
        _state["total"] = sum(len(x.waiting) for x in systems)
        started = time.monotonic()
        odd: list[str] = []
        with ThreadPoolExecutor(max_workers=DOWNLOADS) as pool:
            for n, system in enumerate(systems, 1):
                _state["stage"] = f"{system.name}, {n} of {len(systems)}"
                said = _do_system(provider, system, pool, report)
                if said:
                    odd.append(said)
                    log.warning("Box art: %s", said)
        total, found = _state["total"], _state["found"]
        if total >= LARGE and not found and not _state["working"]:
            odd.insert(0, f"No covers found for any of {total:,} games. Something is wrong: see the log.")
            log.warning("Box art: no covers found for any of %d games. That isn't normal.", total)
        _state["warning"] = " ".join(odd) or None
        if systems:
            report.write()
        if total:
            log.info(
                "Box art: IGDB had covers for %d of %d games without art (%.0f s)",
                found,
                total,
                time.monotonic() - started,
            )
    except httpx.HTTPStatusError as e:
        _state["error"] = _problem(e)
        log.warning(
            "Box art: IGDB lookups stopped: HTTP %s %s", e.response.status_code, e.response.text[:300]
        )
    except reach.SEND_ERRORS as e:
        _state["error"] = "Couldn't reach IGDB. Try again later."
        log.warning("Box art: IGDB lookups stopped: %s", e)
    except Exception:
        _state["error"] = "Something went wrong; see the log."
        log.exception("Box art: IGDB lookups failed")
    finally:
        _state["running"] = False
        _state["stage"] = None
        _state["finished_at"] = _now().isoformat()
        _lock.release()
    return dict(_state)


def start(retry: bool = False, *, auto: bool = False) -> bool:
    """Run in the background. False when IGDB isn't set up or a run is
    already going. ``auto``: startup or a scan asked, which ``box_art_auto``
    can turn off; both have just looked in ES-DE's media folder, which the
    button does here."""
    if auto:
        look_again_if_rules_changed()  # so Settings counts them, even when off
        if not settings.box_art_auto:
            return False
    if IGDBProvider.from_config() is None or _state["running"]:
        return False
    _state["running"] = True  # so a status read right after this sees it
    threading.Thread(
        target=_run_quietly,
        kwargs={"retry": retry, "media_folder": not auto},
        name="igdb_box_art",
        daemon=True,
    ).start()
    return True


def _run_quietly(retry: bool = False, media_folder: bool = False) -> None:
    if media_folder:
        local_media.link_all_safely()
    try:
        run(retry=retry)
    except NotReady:
        pass
