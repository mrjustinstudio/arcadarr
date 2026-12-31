"""Per-system completeness from the loaded No-Intro / Redump dat files.

A system's catalog is every game its dat lists, grouped by base title
("Super Mario 64 (USA)" and "Super Mario 64 (USA) (Rev 1)" are one game).
Each dat name is read for its regions ("(USA, Europe)") and its kind (demo,
beta, prototype, unlicensed, pirate, aftermarket, BIOS, program, or a
non-game Redump category), so a system can be filtered to any region the
dat uses and to the kinds of releases wanted.

A game counts as owned when one of the library's editions has a SHA-1 the
dat lists for it, or a game with the same title is in the library with an
edition; wanted when the title is in the library without one.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import verification
from ..models import Edition, Game, Platform, title_fits

# Region names used in No-Intro and Redump file names. Anything in a
# parenthesised group made only of these (comma-separated) is a region list.
REGIONS: tuple[str, ...] = (
    "USA",
    "Europe",
    "Japan",
    "World",
    "Asia",
    "Australia",
    "Brazil",
    "Canada",
    "China",
    "France",
    "Germany",
    "Hong Kong",
    "Italy",
    "Korea",
    "Netherlands",
    "Spain",
    "Sweden",
    "Taiwan",
    "UK",
    "Russia",
    "Scandinavia",
    "Latin America",
    "Mexico",
    "Poland",
    "Portugal",
    "Greece",
    "Denmark",
    "Finland",
    "Norway",
    "India",
    "Argentina",
    "Austria",
    "Belgium",
    "Switzerland",
    "Croatia",
    "Ireland",
    "New Zealand",
    "South Africa",
    "Turkey",
    "Israel",
    "United Arab Emirates",
    "Unknown",
)
_REGION_SET = {r.lower(): r for r in REGIONS}

# Kinds of release besides a plain licensed game. Keys are what the API takes
# in ``include``; plain games are always included.
KINDS: dict[str, str] = {
    "unlicensed": "Unlicensed",
    "demo": "Demos, samples and kiosk",
    "beta": "Betas and prototypes",
    "pirate": "Pirate",
    "aftermarket": "Aftermarket and homebrew",
    "bios": "BIOS and programs",
    "other": "Non-game discs (applications, video, bonus discs)",
}

_FLAG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("beta", re.compile(r"^(beta|proto|prototype|preproduction|alpha)(\s.*)?$", re.I)),
    ("demo", re.compile(r"^(demo|sample|kiosk|kiosk demo|promo|trial edition)(\s.*)?$", re.I)),
    ("unlicensed", re.compile(r"^unl$", re.I)),
    ("pirate", re.compile(r"^pirate$", re.I)),
    ("aftermarket", re.compile(r"^(aftermarket|homebrew)$", re.I)),
    ("bios", re.compile(r"^(program|test program|sdk build|enhancement chip)$", re.I)),
)
# Redump <category> values that are not games.
_OTHER_CATEGORIES = {
    "applications",
    "educational",
    "multimedia",
    "video",
    "coverdiscs",
    "bonus discs",
    "add-ons",
    "audio",
}
_CATEGORY_KINDS = {"demos": "demo", "preproduction": "beta"}

_GROUP = re.compile(r"\(([^()]*)\)")


@dataclass(frozen=True)
class TitleInfo:
    base: str
    regions: tuple[str, ...]
    kinds: frozenset[str]


def parse_title(name: str, category: str | None = None) -> TitleInfo:
    """Base title, regions and kinds of one dat game name."""
    text = name.strip()
    kinds: set[str] = set()
    if text.lower().startswith("[bios]"):
        kinds.add("bios")
        text = text[6:].strip()
    regions: tuple[str, ...] = ()
    for group in _GROUP.findall(text):
        parts = [p.strip() for p in group.split(",")]
        if not regions and parts and all(p.lower() in _REGION_SET for p in parts):
            regions = tuple(_REGION_SET[p.lower()] for p in parts)
            continue
        for p in parts:
            for kind, rx in _FLAG_PATTERNS:
                if rx.match(p):
                    kinds.add(kind)
    if category:
        cat = category.strip().lower()
        if cat in _OTHER_CATEGORIES:
            kinds.add("other")
        elif cat in _CATEGORY_KINDS:
            kinds.add(_CATEGORY_KINDS[cat])
    base = text.split(" (", 1)[0].split(" [", 1)[0].strip() or text
    return TitleInfo(base=base, regions=regions or ("Unknown",), kinds=frozenset(kinds))


def normalize(title: str) -> str:
    """Comparable form of a title: "Legend of Zelda, The - Ocarina of Time"
    and "The Legend of Zelda: Ocarina of Time" both become
    "legendofzeldaocarinaoftime"."""
    t = title.lower().replace("&", " and ")
    t = re.sub(r",\s*the(?=\s*(?:[-:]|$))", "", t)
    t = re.sub(r"^the\s+", "", t)
    return re.sub(r"[^a-z0-9]+", "", t)


@dataclass
class CatalogGame:
    title: str
    key: str
    names: list[str] = field(default_factory=list)
    regions: set[str] = field(default_factory=set)
    kinds: set[str] = field(default_factory=set)
    sha1s: set[str] = field(default_factory=set)
    # Per dat name: its regions and kinds, so filters apply to the names.
    entries: list[TitleInfo] = field(default_factory=list)


def dats_for(platform: Platform) -> list:
    """Loaded dat indexes for this system: the dat named like the system's
    folder ("Sega - Saturn"), also with a suffix ("Nintendo - Nintendo 64
    (BigEndian)"), or like one of the names No-Intro / Redump use for it
    (platforms.DAT_NAMES: "Commodore - Commodore 64 (Tapes)")."""
    from ..organize.platforms import DAT_NAMES, PLATFORMS

    wanted = {(platform.folder_name or "").strip().lower()}
    wanted |= {p.folder_name.strip().lower() for p in PLATFORMS if p.slug == platform.slug}
    wanted |= {n.strip().lower() for n in DAT_NAMES.get(platform.slug, [])}
    wanted.discard("")
    out = []
    for idx in verification.loaded_dats():
        name = (idx.name or "").strip().lower()
        if any(name == w or name.startswith(w + " (") or name.startswith(w + " - ") for w in wanted):
            out.append(idx)
    return out


def catalog(platform: Platform) -> list[CatalogGame]:
    games: dict[str, CatalogGame] = {}
    seen_names: set[str] = set()
    for idx in dats_for(platform):
        entries = {id(e): e for e in list(idx.by_sha1.values()) + list(idx.by_crc32.values())}
        for e in entries.values():
            info = parse_title(e.title, e.category)
            key = normalize(info.base)
            if not key:
                continue
            g = games.get(key)
            if g is None:
                g = games[key] = CatalogGame(title=info.base, key=key)
            if e.sha1:
                g.sha1s.add(e.sha1)
            if e.title not in seen_names:
                seen_names.add(e.title)
                g.names.append(e.title)
                g.entries.append(info)
                g.regions.update(info.regions)
                g.kinds.update(info.kinds)
    return sorted(games.values(), key=lambda g: g.title.lower())


def _matching_entries(
    g: CatalogGame, regions: set[str], include: set[str], world_counts: bool
) -> list[TitleInfo]:
    out = []
    for info in g.entries:
        if info.kinds - include:
            continue
        if regions:
            rs = set(info.regions)
            if not (rs & regions) and not (world_counts and "World" in rs):
                continue
        out.append(info)
    return out


def completeness(
    s: Session,
    platform: Platform,
    *,
    regions: list[str] | None = None,
    include: list[str] | None = None,
    world_counts: bool = True,
) -> dict:
    """Owned / wanted / missing for a system's dat, filtered by region and kind."""
    region_set = {r for r in (regions or []) if r}
    include_set = {k for k in (include or []) if k in KINDS}
    cat = catalog(platform)

    lib_games = s.scalars(select(Game).where(Game.platform_id == platform.id)).all()
    by_key: dict[str, Game] = {}
    for game in lib_games:
        by_key.setdefault(normalize(game.title), game)
    hashes: dict[str, int] = {}
    for game_id, h in s.execute(
        select(Edition.game_id, Edition.verification_hash)
        .join(Game, Game.id == Edition.game_id)
        .where(Game.platform_id == platform.id, Edition.verification_hash.is_not(None))
    ).all():
        hashes[h.lower()] = game_id
    with_editions = {
        gid
        for (gid,) in s.execute(
            select(Edition.game_id)
            .join(Game, Game.id == Edition.game_id)
            .where(Game.platform_id == platform.id)
        ).all()
    }

    region_totals: dict[str, int] = defaultdict(int)
    kind_totals: dict[str, int] = defaultdict(int)
    items = []
    counts = {"owned": 0, "wanted": 0, "missing": 0}
    for g in cat:
        # Region and kind totals ignore the filter of their own kind, so every
        # chip can show how many games it would add.
        for r in {r for info in _matching_entries(g, set(), include_set, False) for r in info.regions}:
            region_totals[r] += 1
        for k in g.kinds:
            if k in KINDS:
                kind_totals[k] += 1
        matched = _matching_entries(g, region_set, include_set, world_counts)
        if not matched:
            continue
        owned_id = next((hashes[h] for h in g.sha1s if h in hashes), None)
        game = by_key.get(g.key)
        if owned_id is not None or (game is not None and game.id in with_editions):
            status = "owned"
            game_id = owned_id if owned_id is not None else game.id
        elif game is not None:
            status, game_id = "wanted", game.id
        else:
            status, game_id = "missing", None
        counts[status] += 1
        items.append(
            {
                "title": g.title,
                "regions": sorted({r for info in matched for r in info.regions}, key=_region_order),
                "names": [n for n, info in zip(g.names, g.entries, strict=False) if info in matched][:10],
                "kinds": sorted({k for info in matched for k in info.kinds}),
                "status": status,
                "game_id": game_id,
            }
        )

    return {
        "platform": platform.slug,
        "dats": [idx.name for idx in dats_for(platform)],
        "regions": [
            {"region": r, "total": region_totals[r]} for r in sorted(region_totals, key=_region_order)
        ],
        "kinds": [{"kind": k, "label": label, "total": kind_totals.get(k, 0)} for k, label in KINDS.items()],
        "selected_regions": sorted(region_set, key=_region_order),
        "included": sorted(include_set),
        "world_counts": world_counts,
        "total": len(items),
        **counts,
        "items": items,
    }


def _region_order(r: str) -> tuple[int, str]:
    try:
        return (REGIONS.index(r), r)
    except ValueError:
        return (len(REGIONS), r)


def want(s: Session, platform: Platform, titles: list[str]) -> list[Game]:
    """Add the given catalog titles to the library as wanted, monitored games.
    Titles not in the system's dat, or already in the library, are skipped."""
    from .game_status import recompute

    known = {g.key: g for g in catalog(platform)}
    existing = {
        normalize(t) for t in s.scalars(select(Game.title).where(Game.platform_id == platform.id)).all()
    }
    added: list[Game] = []
    for title in titles:
        key = normalize(title)
        g = known.get(key)
        if g is None or key in existing or not title_fits(g.title):
            continue
        existing.add(key)
        game = Game(title=g.title, slug=_slug(g.title), platform_id=platform.id, monitored=True)
        s.add(game)
        added.append(game)
    s.flush()
    for game in added:
        recompute(game, session=s)
    return added


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:255] or "game"
