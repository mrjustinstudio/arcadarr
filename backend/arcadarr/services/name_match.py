"""Matching the library's games to IGDB's, by name.

IGDB's whole list for one system is read first (``online_art``), and the
comparing happens here. The Vault matches the same way; its rules for
similar names and re-releases were checked by eye on 41,000 games. A wrong
cover is worse than none, so anything unclear is left without one:

1. **The same name.** Case, accents, punctuation, "&" and a leading or
   trailing "The" don't count. IGDB's main names come before its other
   names. Then once more with "III" read as "3". One of the other names has
   to say enough by itself: "Tower Toppler" can only be Nebulus, but there
   is more than one "Wizard" (``_Index.sure``).
2. **A similar name** ("near"), for games with no match at all: IGDB's name
   with something more in front ("James Bond 007: Agent Under Fire" for "007
   - Agent Under Fire"), or one of the two without its subtitle ("Arch
   Rivals" for "Arch Rivals: A Basketbrawl!"). It counts only when it leads
   to a single IGDB game that no other game here has, both names hold the
   same numbers, and the year in the file's name (when there is one) fits.

Several games with the same main name on one system are told apart by that
year. If that doesn't settle it, the one that was officially released or that
far more people rated is taken, or else none.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

# Raise when the rules change: every game still without a cover is then
# looked up again, and the covers these rules gave before are compared again
# (services.online_art).
MATCH_VERSION = 2

SAME = "name"  # IGDB's main name
OFFICIAL = "name, only official one"  # several with that name; see _winner
MOST_RATED = "name, most ratings"
OTHER = "other name"  # one of IGDB's other names for it
NEAR = "similar name"
UNCLEAR = "unclear"  # several games by that name
VAGUE = "other name, too common"  # see _Index.sure

_ROMAN = {
    "ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7",
    "viii": "8", "ix": "9", "x": "10", "xi": "11", "xii": "12", "xiii": "13",
}  # fmt: skip
_SKIP_WORDS = {"and", "the"}
_ENGLISH_ARTICLE = re.compile(r"\W*(?:the|a|an)\s", re.IGNORECASE)
_OTHER_ARTICLES = {
    "l", "le", "la", "les", "der", "die", "das", "el", "los", "las",
    "il", "lo", "gli", "het", "een", "un", "une", "ein", "eine",
}  # fmt: skip
# "Last Ninja, The", "Karate Kid - Part II, The", "Clou!, Der", and before a
# subtitle: "Legend of Zelda, The - A Link to the Past".
_MOVED_ARTICLE = re.compile(
    r"^(?P<head>.+?), (?:The|A|An|L'|Le|La|Les|Der|Die|Das|El|Los|Las|Il|Lo|Gli|Het|Een|Un|Une|Ein|Eine)"
    r"(?P<rest>(?: - .*)?)$"
)
# A subtitle with one of these makes it another game, or no game at all:
# "Boulder Dash - Construction Kit" isn't Boulder Dash.
_OTHER_THING = {
    "demo", "preview", "part", "disk", "disc", "side", "level", "levels", "editor", "construction",
    "kit", "expansion", "addon", "data", "scenario", "scenarios", "mission", "missions", "hack", "remix",
    "pack", "collection", "compilation", "sampler", "compendium", "volume", "vol", "chapter", "episode",
    "trainer", "trilogy", "bonus", "extra", "version", "edition", "special", "event", "beta", "proto",
}  # fmt: skip
_YEAR_IN_FILE = re.compile(r"\((19[6-9]\d|20[0-4]\d)\)")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
YEAR = 365 * 24 * 3600  # seconds
RERELEASE_AFTER = 3 * YEAR
# IGDB's numbers for what isn't an official release of its own.
_UNOFFICIAL_TYPES = {5, 12}  # game_type: mod, fork
_UNRELEASED = {6, 7}  # game_status: cancelled, rumored
# "Far more people rated it": at least this many ratings, and this many times
# the next one's.
MIN_RATINGS = 3
RATINGS_LEAD = 3


@dataclass(frozen=True)
class Ours:
    """One game in the library. ``year``: from its file's name, if there."""

    id: int
    title: str
    year: int | None = None


@dataclass(frozen=True)
class Match:
    row: dict  # IGDB's row for the game
    how: str
    image: str | None  # its cover's image id


@dataclass
class Result:
    matches: dict[int, Match] = field(default_factory=dict)
    unclear: set[int] = field(default_factory=set)
    # IGDB's row, for those whose name is too common to be sure of.
    vague: dict[int, dict] = field(default_factory=dict)


# ---- names ----


def file_year(paths: Iterable[str]) -> int | None:
    """The one year the files' names give ("Turmoil (1984)(Bug-Byte).tzx")."""
    years = {int(y) for p in paths for y in _YEAR_IN_FILE.findall(p or "")}
    return years.pop() if len(years) == 1 else None


def words(title: str) -> list[str]:
    """A name's words: lower case, no accents or punctuation, no leading
    "The", and an article the list put at the end taken away."""
    plain = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode()
    moved = _MOVED_ARTICLE.match(plain)
    if moved:
        plain = moved["head"] + moved["rest"]
    out = re.sub(r"[^a-z0-9]+", " ", plain.lower().replace("&", " and ").replace("'", "")).split()
    # Only as a word of its own: the "A" of "A.P.B." or "A-Team" is no article.
    if len(out) > 1 and not moved and _ENGLISH_ARTICLE.match(plain):
        out = out[1:]
    return out


def _loose_words(ws: list[str]) -> list[str]:
    """Roman numbers as digits, and no "and", "the" or foreign article."""
    if len(ws) > 1 and ws[0] in _OTHER_ARTICLES:
        ws = ws[1:]
    return [_ROMAN.get(w, w) for w in ws if w not in _SKIP_WORDS]


def key(title: str) -> str:
    """What names are compared by: "Pac-Man", "Pac Man" and "Pacman" are one."""
    return "".join(words(title))


def _numbers(loose: list[str]) -> tuple[str, ...]:
    return tuple(sorted(w.lstrip("0") or "0" for w in loose if w.isdigit()))


def _titles(title: str) -> list[str]:
    """The title, then each half when it has two ("Air-Sea Battle ~ Target Fun")."""
    halves = [p.strip() for p in title.split(" ~ ")]
    return [title, *(p for p in halves if p)] if len(halves) > 1 else [title]


def _cut(name: str) -> tuple[str, str] | None:
    """A name's main part and its subtitle, or None when it has none."""
    cuts = [(i, sep) for sep in (": ", " - ") if (i := name.find(sep)) > 0]
    if not cuts:
        return None
    i, sep = min(cuts)
    return name[:i], name[i + len(sep) :]


# "Sid Meier's Pirates!" is Pirates!, "Rick Davis' World Trophy Soccer" too.
_WHOSE = re.compile(r"^[^:]*?\w(?:'s|s')\s+(?=\S)")


def _parts(name: str) -> list[str]:
    """What a name may go by for short: the part before or after its first
    break, and what's left without whose it is."""
    cut = _cut(name)
    whose = _WHOSE.match(name.replace("\u2019", "'"))
    return [*(cut or ()), *([name[whose.end() :]] if whose else [])]


def _names(row: dict) -> list[tuple[str, str]]:
    """Every name IGDB gives a game: its main name, then its other names."""
    named = [(row.get("name"), SAME)]
    for extra in ("alternative_names", "game_localizations"):
        named += [(a.get("name"), OTHER) for a in row.get(extra) or [] if isinstance(a, dict)]
    return [(name, how) for name, how in named if isinstance(name, str) and name.strip()]


# ---- dates ----


def _dates(row: dict) -> list[tuple[object, int]]:
    """(platform, date) for each dated release."""
    return [
        (d.get("platform"), d["date"])
        for d in row.get("release_dates") or []
        if isinstance(d, dict) and isinstance(d.get("date"), int)
    ]


def _first(row: dict) -> int | None:
    first = row.get("first_release_date")
    return first if isinstance(first, int) else min((d for _, d in _dates(row)), default=None)


def _years(row: dict, platforms: set[int]) -> set[int]:
    """The years it came out on this system, or else anywhere."""
    dates = [d for p, d in _dates(row) if p in platforms]
    if not dates and (first := _first(row)) is not None:
        dates = [first]
    # Not fromtimestamp: Windows refuses dates before 1970.
    return {(_EPOCH + timedelta(seconds=d)).year for d in dates if -30 * YEAR < d < 100 * YEAR}


def _launch(rows: list[dict], platforms: set[int]) -> int | None:
    """About when the system came out: its earliest releases on IGDB,
    skipping the first 1% in case of a mistyped year."""
    here = sorted(d for row in rows for p, d in _dates(row) if p in platforms)
    return here[len(here) // 100] if here else None


def _new_here(row: dict, platforms: set[int], launch: int | None) -> bool:
    """False for a much older game sold again on this system: it came out
    over a year before the system did, and not here within 3 years."""
    first = _first(row)
    if first is None or launch is None or first >= launch - YEAR:
        return True
    here = [d for p, d in _dates(row) if p in platforms]
    return bool(here) and min(here) - first <= RERELEASE_AFTER


# ---- matching ----


def image(row: dict) -> str | None:
    """The image id of a game's cover."""
    cover = row.get("cover")
    found = cover.get("image_id") if isinstance(cover, dict) else None
    return found if isinstance(found, str) and re.fullmatch(r"[a-z0-9]{1,40}", found) else None


def _ratings(row: dict) -> int:
    n = row.get("total_rating_count")
    return n if isinstance(n, int) else 0


class _Index:
    """One system's IGDB games by name, and by the shorter forms of it.
    ``titles``: ours, to know which words are common on this system."""

    def __init__(self, rows: list[dict], platforms: set[int], titles: Iterable[str] = ()):
        self.rows = {r["id"]: r for r in rows if isinstance(r.get("id"), int)}
        self.platforms = platforms
        self.launch = _launch(rows, platforms)
        self.exact: dict[str, dict[int, str]] = {}
        self.loose: dict[str, dict[int, str]] = {}
        # Shorter forms -> (IGDB id, the numbers in the whole name).
        self.ends: dict[str, set[tuple[int, tuple[str, ...]]]] = {}
        self.heads: dict[str, set[tuple[int, tuple[str, ...]]]] = {}
        self.tails: dict[str, set[tuple[int, tuple[str, ...]]]] = {}
        self.numbers: dict[str, set[tuple[int, tuple[str, ...]]]] = {}
        for rid, row in self.rows.items():
            for name, how in _names(row):
                self._add(rid, name, how)
        # In how many different names, ours and IGDB's, each word is.
        names = {tuple(_loose_words(words(t))) for t in titles}
        names |= {
            tuple(_loose_words(words(r["name"])))
            for r in self.rows.values()
            if isinstance(r.get("name"), str)
        }
        spelled = {"".join(n): n for n in names}  # "Pac-Man" and "Pacman" count once
        self.common = Counter(w for n in spelled.values() for w in set(n))

    def _add(self, rid: int, name: str, how: str) -> None:
        ws = words(name)
        loose = _loose_words(ws)
        if not loose:
            return
        self.exact.setdefault("".join(ws), {}).setdefault(rid, how)
        self.loose.setdefault("".join(loose), {}).setdefault(rid, how)
        entry = (rid, _numbers(loose))
        self.numbers.setdefault("".join(loose), set()).add(entry)
        for i in range(1, len(loose) - 2):
            self.ends.setdefault("".join(loose[i:]), set()).add(entry)
        parts = _cut(name)
        if parts:
            head, tail = (_loose_words(words(p)) for p in parts)
            if head and not _OTHER_THING & set(tail):
                self.heads.setdefault("".join(head), set()).add(entry)
            if tail:
                self.tails.setdefault("".join(tail), set()).add(entry)

    def same(self, title: str) -> tuple[str, dict[int, str]]:
        """IGDB games with exactly this name: id -> which kind of name.
        And the part of the title that gave them, if it has two."""
        for t in _titles(title):
            if (k := key(t)) and (hits := self.exact.get(k)):
                return t, hits
        for t in _titles(title):
            if (k := "".join(_loose_words(words(t)))) and (hits := self.loose.get(k)):
                return t, hits
        return title, {}

    def sure(self, title: str, rid: int, year: int | None) -> bool:
        """Whether a name that's only one of IGDB's other names for a game
        says enough. "Tank", "Boss" or "Cup Final" may well be another game
        that IGDB doesn't have, so a short or everyday name needs more: the
        year in the file's name, or to be part of the game's main name."""
        row = self.rows[rid]
        if year is not None and any(abs(y - year) <= 1 for y in self._years([rid])):
            return True
        loose = _loose_words(words(title))
        if len(loose) >= 3:
            return True
        k = "".join(loose)
        names = [n for n, _ in _names(row)]
        main = _loose_words(words(names[0])) if names else []
        short = {"".join(_loose_words(words(p))) for n in names for p in _parts(n)}
        first = loose[:-1] if loose[-1] in ("i", "1") else loose  # "Ultima I"
        if k == "".join(main) or first == main or k in short:
            return True
        real = [w for w in loose if not w.isdigit()] or loose
        rarest = min(real, key=lambda w: self.common[w])
        seen, shared = self.common[rarest], rarest in main
        if len(loose) == 1:
            return seen <= 3 and len(k) >= (3 if shared else 5)
        return seen <= (9 if shared else 4)

    def pick(self, hits: dict[int, str], year: int | None) -> Match | None:
        """The one game these are, or None when they're several games."""
        how = SAME if SAME in hits.values() else OTHER
        ids = {rid for rid, h in hits.items() if h == how}
        # An edition or port of another one here is that game too.
        parents = {rid: self._parents(rid) & ids for rid in ids}
        kin: dict[int, set[int]] = {rid: {rid} for rid in ids if not parents[rid]}
        if not kin:  # they name each other: take the first
            kin = {min(ids): set(ids)}
        for rid, above in parents.items():
            for top in above & kin.keys():
                kin[top].add(rid)
        if len(kin) > 1 and year is not None:
            fits = {t: k for t, k in kin.items() if any(abs(y - year) <= 1 for y in self._years(k))}
            kin = fits or {t: k for t, k in kin.items() if not self._years(k)}
        if len(kin) > 1 and how == SAME:
            kin, how = self._winner(kin)
        if len(kin) != 1:
            return None
        top, family = next(iter(kin.items()))
        picture = image(self.rows[top]) or next(
            (i for r in sorted(family) if (i := image(self.rows[r]))), None
        )
        return Match(self.rows[top], how, picture)

    def _winner(self, kin: dict[int, set[int]]) -> tuple[dict[int, set[int]], str]:
        """Of several games with one name, the only official release, or else
        the one far more people rated. All of them when neither settles it."""
        official = {
            t: k
            for t, k in kin.items()
            if self.rows[t].get("game_type") not in _UNOFFICIAL_TYPES
            and self.rows[t].get("game_status") not in _UNRELEASED
        }
        if len(official) == 1:
            return official, OFFICIAL
        rated = {t: max(_ratings(self.rows[r]) for r in k) for t, k in (official or kin).items()}
        first, second = sorted(rated, key=lambda t: -rated[t])[:2]
        if rated[first] >= max(MIN_RATINGS, RATINGS_LEAD * rated[second]):
            return {first: kin[first]}, MOST_RATED
        return kin, SAME

    def _parents(self, rid: int) -> set[int]:
        row = self.rows[rid]
        return {
            p for p in (row.get("version_parent"), row.get("parent_game")) if isinstance(p, int) and p != rid
        }

    def _years(self, ids: Iterable[int]) -> set[int]:
        return {y for rid in ids for y in _years(self.rows[rid], self.platforms)}

    def near(self, g: Ours, computer: bool) -> set[int]:
        """IGDB games whose name is a longer or shorter form of this one's.
        Short, everyday names ("Soccer") need more words before they count."""
        # A pack of two goes by the game it starts with.
        pack = g.title.split(" + ")
        if len(pack) == 2 and (hits := self.same(pack[0])[1]):
            return set(hits) if len(hits) == 1 else set()
        ids: set[int] = set()
        for title in _titles(g.title):
            loose = _loose_words(words(title))
            k, n, numbers = "".join(loose), len(loose), _numbers(loose)
            if not k:
                continue
            found: set[tuple[int, tuple[str, ...]]] = set()
            if n >= 3:
                found |= self.ends.get(k, set())
            if n >= 2:
                found |= self.heads.get(k, set())
            # Computers have thousands of home-made games with one-word names.
            if n >= 2 or (len(k) >= 6 and not computer):
                found |= self.tails.get(k, set())
            ids |= {rid for rid, theirs in found if theirs == numbers}
            # One half of this name ("Baseball Stars - Pocket Sports Series",
            # "Taiho Shichau zo - You're Under Arrest"). Often a famous older
            # game sold again here, so the dates have to fit too. Not on
            # computers, where it's mostly home-made levels for a known game.
            parts = None if computer else _cut(title)
            if parts and not _OTHER_THING & set(words(parts[1])):
                head, tail = (_loose_words(words(p)) for p in parts)
                halves = [h for h, least in ((head, 2), (tail, 3)) if len(h) >= least]
                ids |= {
                    rid
                    for half in halves
                    for rid, theirs in self.numbers.get("".join(half), set())
                    if theirs == numbers and _new_here(self.rows[rid], self.platforms, self.launch)
                }
        if g.year is not None:
            ids = {
                rid for rid in ids if not (ys := self._years([rid])) or any(abs(y - g.year) <= 2 for y in ys)
            }
        return ids


def match(games: list[Ours], rows: list[dict], platforms: Iterable[int], *, computer: bool = False) -> Result:
    """Match one system's games to IGDB's rows for it. Give every game of
    the system, not only those that need a cover: a similar name may not
    take an IGDB game that another game here already is."""
    index = _Index(rows, set(platforms), (g.title for g in games))
    out = Result()
    taken: set[int] = set()
    rest: list[Ours] = []
    for g in games:
        title, hits = index.same(g.title)
        found = index.pick(hits, g.year) if hits else None
        if found and found.how == OTHER and not index.sure(title, found.row["id"], g.year):
            out.vague[g.id] = found.row
            hits = {}
        if not hits:
            rest.append(g)
            continue
        taken |= set(hits)
        if found:
            out.matches[g.id] = found
        else:
            out.unclear.add(g.id)
    near = {}
    for g in rest:
        ids = index.near(g, computer)
        if len(ids) == 1:
            near[g.id] = next(iter(ids))
    claims = Counter(near.values())
    for gid, rid in near.items():
        if claims[rid] == 1 and rid not in taken:
            row = index.rows[rid]
            out.matches[gid] = Match(row, NEAR, image(row))
            out.vague.pop(gid, None)
    return out
