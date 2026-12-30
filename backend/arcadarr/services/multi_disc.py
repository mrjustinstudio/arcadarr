"""Multi-disc games: one game per ES-DE ".m3u" folder, and a disc count.

ES-DE shows a folder whose name ends in ".m3u" ("0 Grad Nord (8873).m3u/")
as one game: the folder holds the discs and a playlist of the same name.
The library scan used to walk into those folders and make a game of every
disc file, named after the file ("0GRADNO1"). Now the scan names the game
after the folder (``folder_title``), and :func:`regroup` folds games made
the old way into one game per folder: the discs move to it, anything that
pointed at a folded game (grabs, collections, artwork...) moves with them,
and the emptied games are deleted. Box art is kept: a game that already has
it is the one kept where possible, and the startup / after-scan box art pass
fills in the rest. Nothing is ever written to the library itself.

:func:`recount` sets ``Game.disc_count`` (None for single-disc games) from
the game's files: the discs in its ".m3u" folder, or the disc markers in its
file names ("(Disc 2)", "_Disk3", "Side B").
"""

from __future__ import annotations

import logging
import re
import threading
from collections import defaultdict

from sqlalchemy import delete, func, insert, select, update

from ..db import SessionLocal
from ..models import (
    Artwork,
    BlocklistEntry,
    CompanionFile,
    DiscoveredCandidate,
    Edition,
    Game,
    Grab,
    LibraryAuditIssue,
    Release,
    collection_game,
)
from . import game_status
from .dat_catalog import _slug, normalize, parse_title
from .lifecycle import busy_work

log = logging.getLogger(__name__)

_SEP = re.compile(r"[\\/]")
_PLAYLISTS = {".m3u", ".m3u8"}
# "(Disc 2)", "(Disk 1 of 3)", "_Disk3", " - Side B": which disc a file is.
_MARKER = re.compile(r"(?:^|[\s_\-(])(?:disc|disk|side)[\s_]*(\d+|[a-d])(?![a-z0-9])", re.IGNORECASE)
# Same rule the scan uses to drop a disc suffix from a title.
_DISK_SUFFIX = re.compile(
    r"(?:^|[\s_\-]+)(?:disk|disc|side)[\s_]*(?:\d+|[a-d])(?:[\s_]*of[\s_]*\d+)?$", re.IGNORECASE
)
BATCH = 500
_lock = threading.Lock()

# Tables whose rows belong to a game, moved to the kept game on a fold.
_REFS = [
    (Grab, Grab.game_id),
    (Release, Release.game_id),
    (Artwork, Artwork.game_id),
    (CompanionFile, CompanionFile.game_id),
    (BlocklistEntry, BlocklistEntry.game_id),
    (LibraryAuditIssue, LibraryAuditIssue.game_id),
    (DiscoveredCandidate, DiscoveredCandidate.added_game_id),
]


def folder_of(path: str) -> tuple[str, str] | None:
    """``(folder path, folder name)`` of the ".m3u" folder a file sits in,
    or None. Takes "/" and "\\" paths alike."""
    parts = _SEP.split(path)
    for i in range(len(parts) - 2, -1, -1):  # the last part is the file
        if parts[i].lower().endswith(".m3u"):
            return path[: len("/".join(parts[: i + 1]))], parts[i]
    return None


def folder_title(folder_name: str) -> str:
    """The game's title from its folder: "0 Grad Nord (8873).m3u" -> "0 Grad Nord"."""
    stem = folder_name[:-4] if folder_name.lower().endswith(".m3u") else folder_name
    base = parse_title(stem).base
    return _DISK_SUFFIX.sub("", base).strip(" _-") or base


def _stem_ext(path: str) -> tuple[str, str]:
    name = _SEP.split(path)[-1]
    stem, dot, ext = name.rpartition(".")
    return (stem, "." + ext.lower()) if dot else (name, "")


def _by_markers(files: list[tuple[str, str]]) -> int:
    """Discs named by their markers. "Game.atr" beside "Game - Disk 2.atr"
    and "Game - Disk 3.atr" is disc 1, so that makes three."""
    marks: dict[str, set[str]] = defaultdict(set)
    unmarked: set[str] = set()
    for stem, ext in files:
        m = _MARKER.search(stem)
        if m:
            marks[m.group(1).lower()].add(ext)
        else:
            unmarked.add(ext)
    n = len(marks)
    if n and "1" not in marks and all(k.isdigit() for k in marks) and unmarked & set().union(*marks.values()):
        n += 1
    return n


def count_discs(paths: list[str]) -> int | None:
    """How many discs a game's files make up, or None for one."""
    in_folder: dict[str, list[str]] = defaultdict(list)
    loose: list[str] = []
    for p in paths:
        f = folder_of(p)
        (in_folder[f[0]] if f else loose).append(p)
    best = 0
    for files in in_folder.values():
        found = {(stem.lower(), ext) for stem, ext in map(_stem_ext, files) if ext not in _PLAYLISTS}
        n = _by_markers(sorted(found))
        # A folder's discs need no markers ("WILLOW0.D64", "WILLOW1.D64"...).
        best = max(best, n if n >= 2 else len({stem for stem, _ in found}))
    best = max(best, _by_markers([_stem_ext(p) for p in loose]))
    return best if best >= 2 else None


def _chunks(items, n=BATCH):
    items = list(items)
    for i in range(0, len(items), n):
        yield items[i : i + n]


def regroup(s) -> dict:
    """Fold the games of each ".m3u" folder into one game named after it."""
    out = {"folders": 0, "moved": 0, "renamed": 0, "created": 0, "deleted": 0}
    rows = s.execute(
        select(Edition.id, Edition.game_id, Edition.file_path, Game.platform_id)
        .join(Game, Game.id == Edition.game_id)
        .where(func.lower(Edition.file_path).like("%.m3u%"))
    ).all()
    groups: dict[tuple[int, str, str], list[tuple[int, int]]] = defaultdict(list)
    for eid, gid, path, pid in rows:
        f = folder_of(path)
        if f:
            groups[(pid, f[0], f[1])].append((eid, gid))
    if not groups:
        return out

    # Which folders (None = outside any) each of these games has files in.
    gids = {gid for eds in groups.values() for _, gid in eds}
    homes: dict[int, set] = defaultdict(set)
    for chunk in _chunks(gids):
        for gid, path in s.execute(
            select(Edition.game_id, Edition.file_path).where(Edition.game_id.in_(chunk))
        ):
            f = folder_of(path)
            homes[gid].add(f[0] if f else None)
    info = {
        gid: (title, art, url, monitored)
        for chunk in _chunks(gids)
        for gid, title, art, url, monitored in s.execute(
            select(Game.id, Game.title, Game.local_cover_path, Game.cover_url, Game.monitored).where(
                Game.id.in_(chunk)
            )
        )
    }
    by_key: dict[tuple[int, str], int] = {}
    for gid, pid, title in s.execute(
        select(Game.id, Game.platform_id, Game.title)
        .where(Game.platform_id.in_({pid for pid, _, _ in groups}))
        .order_by(Game.id)
    ):
        by_key.setdefault((pid, normalize(title)), gid)

    heir: dict[int, int] = {}  # folded game -> the game its discs went to
    keepers: set[int] = set()
    for (pid, folder, name), eds in sorted(groups.items()):
        title = folder_title(name)
        key = (pid, normalize(title))
        owners = sorted({gid for _, gid in eds})
        keeper = by_key.get(key)
        if keeper in info and homes[keeper] <= {folder} and info[keeper][0] != title:
            # An old disc game whose name only loosely matched ("BERANI-A"
            # for "Berania") takes the folder's name.
            s.execute(update(Game).where(Game.id == keeper).values(title=title, slug=_slug(title)))
            info[keeper] = (title, *info[keeper][1:])
            out["renamed"] += 1
        if keeper is None:
            only_here = [g for g in owners if homes[g] == {folder}]
            if only_here:
                # Keep a game that has box art, so the art stays.
                keeper = sorted(only_here, key=lambda g: (info[g][1] is None and info[g][2] is None, g))[0]
                old = normalize(info[keeper][0])
                if by_key.get((pid, old)) == keeper:
                    del by_key[(pid, old)]
                s.execute(
                    update(Game)
                    .where(Game.id == keeper)
                    .values(title=title, slug=_slug(title), online_art_checked_at=None)
                )
                out["renamed"] += 1
            else:
                g = Game(
                    title=title,
                    slug=_slug(title),
                    platform_id=pid,
                    monitored=any(info[o][3] for o in owners),
                )
                s.add(g)
                s.flush()
                keeper = g.id
                out["created"] += 1
            by_key[key] = keeper
        if len(owners) == 1 and owners[0] == keeper:
            continue
        out["folders"] += 1
        keepers.add(keeper)
        move = [eid for eid, gid in eds if gid != keeper]
        for chunk in _chunks(move):
            s.execute(update(Edition).where(Edition.id.in_(chunk)).values(game_id=keeper))
        out["moved"] += len(move)
        for gid in owners:
            if gid != keeper:
                heir.setdefault(gid, keeper)
                homes[gid].discard(folder)
        homes[keeper].add(folder)

    # Games left with no files: move what pointed at them, then delete them.
    # In batches: on the first run there are over a thousand.
    still_used: set[int] = set()
    for chunk in _chunks(heir):
        still_used |= set(s.scalars(select(Edition.game_id).where(Edition.game_id.in_(chunk)).distinct()))
    emptied = sorted(g for g in heir if g not in still_used)
    for model, col in _REFS:
        for chunk in _chunks(emptied):
            for gid in set(s.scalars(select(col).where(col.in_(chunk)).distinct())):
                s.execute(update(model).where(col == gid).values({col.key: heir[gid]}))
    for chunk in _chunks(emptied):
        links = s.execute(
            select(collection_game.c.collection_id, collection_game.c.game_id).where(
                collection_game.c.game_id.in_(chunk)
            )
        ).all()
        for cid, gid in links:
            to = heir[gid]
            have = s.scalar(
                select(func.count())
                .select_from(collection_game)
                .where(collection_game.c.collection_id == cid, collection_game.c.game_id == to)
            )
            if not have:
                s.execute(insert(collection_game).values(collection_id=cid, game_id=to))
        if links:
            s.execute(delete(collection_game).where(collection_game.c.game_id.in_(chunk)))
    # The kept game takes over "monitored" and, if it has none, box art.
    kept_art: dict[int, bool] = {}
    for chunk in _chunks({heir[g] for g in emptied}):
        for gid, art, url in s.execute(
            select(Game.id, Game.local_cover_path, Game.cover_url).where(Game.id.in_(chunk))
        ):
            kept_art[gid] = bool(art or url)
    changes: dict[int, dict] = defaultdict(dict)
    for gid in emptied:
        to = heir[gid]
        _title, art, url, monitored = info[gid]
        if monitored:
            changes[to]["monitored"] = True
        if (art or url) and not kept_art.get(to):
            changes[to]["local_cover_path" if art else "cover_url"] = art or url
            kept_art[to] = True
    for to, values in changes.items():
        s.execute(update(Game).where(Game.id == to).values(**values))
    for chunk in _chunks(emptied):
        s.execute(delete(Game).where(Game.id.in_(chunk)))
    out["deleted"] = len(emptied)
    s.commit()
    s.expire_all()
    for gid in keepers:
        g = s.get(Game, gid)
        if g is not None:
            game_status.recompute(g, session=s)
    s.commit()
    return out


def recount(s) -> int:
    """Set every game's ``disc_count``. Returns how many changed."""
    paths: dict[int, list[str]] = defaultdict(list)
    for gid, path in s.execute(select(Edition.game_id, Edition.file_path)):
        paths[gid].append(path)
    changes = [
        {"id": gid, "disc_count": n}
        for gid, now in s.execute(select(Game.id, Game.disc_count))
        if (n := count_discs(paths.get(gid, []))) != now
    ]
    for chunk in _chunks(changes):
        s.execute(update(Game), chunk)
    s.commit()
    return len(changes)


@busy_work("multi-disc regrouping")
def refresh() -> dict:
    """Regroup ".m3u" folders, then recount discs. Safe to run any time."""
    with _lock, SessionLocal() as s:
        out = regroup(s)
        out["recounted"] = recount(s)
    if out["folders"] or out["renamed"] or out["deleted"]:
        log.info(
            "Multi-disc: %d .m3u folders made one game each (%d files moved, %d games renamed, "
            "%d made, %d emptied games removed)",
            out["folders"],
            out["moved"],
            out["renamed"],
            out["created"],
            out["deleted"],
        )
    return out


def refresh_safely() -> dict | None:
    try:
        return refresh()
    except Exception:  # logged; a startup or scan must not fail over this
        log.exception("Multi-disc: regrouping failed")
        return None
