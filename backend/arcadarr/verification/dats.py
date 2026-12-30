"""Parse Logiqx-format ``.dat`` XML files (No-Intro and Redump) into a
hash-indexed lookup table.

Both No-Intro and Redump publish their datfiles in the same Logiqx
DTD: a single ``<datafile>`` root with a ``<header>`` and many
``<game>`` elements, each containing one or more ``<rom>`` entries
with ``size``, ``crc``, ``md5``, and ``sha1`` attributes. We index by
SHA-1 (canonical) and fall back to CRC32 when SHA-1 is missing.

Source classification:

1. If the dat file lives under a ``no-intro`` / ``nointro`` directory,
   it's classified as ``nointro``. Same for ``redump``.
2. Otherwise the ``<header>/<homepage>`` and ``<header>/<url>`` fields
   are scanned for ``no-intro.org`` or ``redump.org``.
3. If neither classifies, the source is left as ``"unknown"`` — the
   entry still loads, but ``verify_rom`` won't claim a No-Intro /
   Redump verification stamp.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from ..words import tr

# Compiled here so dat-loading is a pure CPU task — no logging, no DB.
BAD_DUMP_PATTERN = re.compile(r"\[b\d*\]|\(Bad(?:\s*Dump)?\)", re.IGNORECASE)


@dataclass(frozen=True)
class DatEntry:
    """One ROM entry from a dat file."""

    title: str
    file_name: str
    size: int
    sha1: str | None
    crc32: str | None
    md5: str | None
    category: str | None
    is_bad_dump: bool


@dataclass
class DatIndex:
    """Hash-indexed view of one or more dat files from a single source."""

    source: str  # "nointro" | "redump" | "unknown"
    name: str
    version: str | None = None
    path: str | None = None
    by_sha1: dict[str, DatEntry] = field(default_factory=dict)
    by_crc32: dict[str, DatEntry] = field(default_factory=dict)

    @property
    def entry_count(self) -> int:
        # Each entry is indexed by both hash, but we count unique objects.
        return len({id(e) for e in self.by_sha1.values()} | {id(e) for e in self.by_crc32.values()})

    def lookup_sha1(self, sha1: str) -> DatEntry | None:
        if not sha1:
            return None
        return self.by_sha1.get(sha1.lower())

    def lookup_crc32(self, crc32: str) -> DatEntry | None:
        if not crc32:
            return None
        return self.by_crc32.get(crc32.lower())


def parse_dat_file(path: Path) -> DatIndex:
    """Parse one dat file via ``iterparse`` so we don't hold the whole
    XML tree in memory — Redump dats can be 50MB+. We clear each
    ``<game>`` element after extracting its ``<rom>`` rows."""

    # First pass: read the header (small, top of the file). We do this
    # via the same iterparse so we never load the whole tree.
    header_name: str | None = None
    header_version: str | None = None
    header_blob = ""
    root_tag: str | None = None

    iterator = ET.iterparse(path, events=("start", "end"))
    iterator = iter(iterator)

    # Pull root element from the first ``start`` event.
    try:
        event, elem = next(iterator)
    except StopIteration as exc:
        raise ValueError(tr("Empty XML file: {path}", path=path)) from exc
    if event != "start":
        raise ValueError(tr("Unexpected event ordering in {path}", path=path))
    root_tag = elem.tag
    if root_tag.lower() != "datafile":
        raise ValueError(tr("Not a Logiqx datfile (root tag: {root_tag})", root_tag=root_tag))

    # Collect synthetic header + classify source up front so the rest
    # of the pass can stream through games without keeping state.
    header_seen = False

    def _stream_games():
        """Yield each completed <game> element so the caller can
        extract its data and free memory."""
        nonlocal header_name, header_version, header_blob, header_seen
        depth = 0
        for ev, e in iterator:
            if ev == "start":
                depth += 1
                continue
            if ev != "end":
                continue
            depth -= 1
            tag = e.tag.lower()
            if tag == "header" and not header_seen:
                header_name = e.findtext("name")
                header_version = e.findtext("version")
                header_blob = " ".join(
                    filter(
                        None,
                        [
                            e.findtext("homepage") or "",
                            e.findtext("url") or "",
                            e.findtext("description") or "",
                            e.findtext("name") or "",
                        ],
                    )
                ).lower()
                header_seen = True
                e.clear()
                continue
            if tag == "game":
                yield e
                e.clear()

    name = path.stem
    version: str | None = None
    source = "unknown"
    games = _stream_games()

    # We need the header before classification. The header sits before
    # the first ``<game>``, so we peek at the first yielded game (or
    # exhaust the stream if there are none) — by then the header has
    # been consumed.
    first_game: ET.Element | None = None
    try:
        first_game = next(games)
    except StopIteration:
        first_game = None

    name = header_name or path.stem
    version = header_version
    source = _classify_source_stream(path, header_blob)
    index = DatIndex(source=source, name=name, version=version, path=str(path))

    def _process_game(game: ET.Element) -> None:
        game_name = game.get("name") or ""
        category = game.findtext("category")
        is_bad = _is_bad_dump(game_name, category)
        for rom in game.findall("rom"):
            entry = DatEntry(
                title=game_name,
                file_name=rom.get("name") or "",
                size=int(rom.get("size") or 0),
                sha1=(rom.get("sha1") or "").lower() or None,
                crc32=(rom.get("crc") or "").lower() or None,
                md5=(rom.get("md5") or "").lower() or None,
                category=category,
                is_bad_dump=is_bad,
            )
            if entry.sha1:
                # First occurrence wins — repeated SHA-1s usually
                # indicate the same canonical dump cited in multiple
                # <game> blocks.
                index.by_sha1.setdefault(entry.sha1, entry)
            if entry.crc32:
                index.by_crc32.setdefault(entry.crc32, entry)

    if first_game is not None:
        _process_game(first_game)
    for game in games:
        _process_game(game)

    return index


def _classify_source_stream(path: Path, header_blob: str) -> str:
    parts_lc = {p.lower() for p in path.parts}
    if "no-intro" in parts_lc or "nointro" in parts_lc:
        return "nointro"
    if "redump" in parts_lc:
        return "redump"
    if "no-intro" in header_blob:
        return "nointro"
    if "redump" in header_blob:
        return "redump"
    return "unknown"


def load_dats_dir(dats_dir: Path) -> list[DatIndex]:
    """Walk ``dats_dir`` and return one DatIndex per parseable .dat / .xml file."""
    if not dats_dir.exists():
        return []
    out: list[DatIndex] = []
    for path in sorted(dats_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in {".dat", ".xml"}:
            continue
        try:
            out.append(parse_dat_file(path))
        except (ET.ParseError, ValueError):
            # Malformed dat — skip it. Operators see what loaded via the
            # /api/system/dats endpoint, and the absence is itself the signal.
            continue
    return out


def _classify_source(path: Path, header: ET.Element | None) -> str:
    parts_lc = {p.lower() for p in path.parts}
    if "no-intro" in parts_lc or "nointro" in parts_lc:
        return "nointro"
    if "redump" in parts_lc:
        return "redump"
    if header is not None:
        blob = " ".join(
            filter(
                None,
                [
                    header.findtext("homepage") or "",
                    header.findtext("url") or "",
                    header.findtext("description") or "",
                    header.findtext("name") or "",
                ],
            )
        ).lower()
        if "no-intro" in blob:
            return "nointro"
        if "redump" in blob:
            return "redump"
    return "unknown"


def _is_bad_dump(name: str, category: str | None) -> bool:
    if category and category.strip().lower() in {"bad", "bad dump", "baddump"}:
        return True
    if BAD_DUMP_PATTERN.search(name or ""):
        return True
    return False
