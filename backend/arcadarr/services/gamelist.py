"""EmulationStation / ES-DE / Batocera ``gamelist.xml`` — build and write.

``render()`` builds the XML for one platform from the metadata Arcadarr
already has (title, description, dates, developer, publisher, genres,
rating, cover). The download endpoint in ``api/platforms.py`` uses it
as-is.

``write_platform()`` writes the file to disk so the front-end shows new
games without a re-scrape. It runs after each import when
``gamelist.auto_write`` is on, and from Settings > Maintenance on demand.

Where the file goes:

- ``gamelist.directory`` empty: next to the ROMs, in
  ``<library>/<platform folder>/gamelist.xml`` (RetroPie, Batocera and
  ES-DE with "legacy gamelist file location" on). With several library
  folders, one in each writable folder that holds the system, listing the
  ROMs in that folder. Read-only folders are never written to.
- ``gamelist.directory`` set: ``<directory>/<platform folder>/gamelist.xml``.
  ES-DE keeps its gamelists apart from the ROMs, in
  ``~/ES-DE/gamelists/<system>/``, and its system folders are named like
  the ROM folders, so point this at ``~/ES-DE/gamelists``.

Paths inside the file are relative to the ROM folder (``./Game.sfc``,
``./Sub/Game.sfc``), which is what every EmulationStation fork expects.

An existing file is merged, never replaced wholesale: entries for games
Arcadarr doesn't know stay as they are, and for games it does know only
the fields it writes are updated, so play counts, favourites and the
front-end's own scraped media survive. A file that doesn't parse is left
alone and the write is reported as failed.

ES-DE reads gamelists at start-up and may write its own copy on exit, so
the new entries show after the next restart of the front-end.
"""

from __future__ import annotations

import html
import logging
import os
import xml.etree.ElementTree as ET
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import runtime_config
from ..config import settings
from ..models import Edition, Game, Platform
from ..words import tr
from .lifecycle import busy_work
from .moving_over import safe_files

log = logging.getLogger(__name__)

AUTO_WRITE_KEY = "gamelist.auto_write"
DIRECTORY_KEY = "gamelist.directory"

SETTINGS_KEYS: tuple[str, ...] = (AUTO_WRITE_KEY, DIRECTORY_KEY)
SECRET_SETTINGS: tuple[str, ...] = ()

# The tags Arcadarr owns inside a <game>. Anything else is left alone.
OWNED_TAGS = ("name", "desc", "releasedate", "developer", "publisher", "genre", "rating", "image")


def _truthy(value) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def auto_write_enabled() -> bool:
    return _truthy(runtime_config.get_with_fallback(AUTO_WRITE_KEY))


def _best_editions(s: Session, platform: Platform) -> list[tuple[Game, Edition]]:
    games = s.scalars(select(Game).where(Game.platform_id == platform.id).order_by(Game.title)).all()
    out: list[tuple[Game, Edition]] = []
    for game in games:
        edition = s.scalar(
            select(Edition).where(Edition.game_id == game.id).order_by(Edition.quality_score.desc()).limit(1)
        )
        if edition is not None and edition.file_path:
            out.append((game, edition))
    return out


def _fields(game: Game) -> dict[str, str]:
    """The tag -> text values Arcadarr writes for one game."""
    fields: dict[str, str] = {"name": game.title}
    if game.description:
        fields["desc"] = game.description
    if game.release_date:
        # EmulationStation wants yyyymmddT000000.
        fields["releasedate"] = game.release_date.strftime("%Y%m%dT000000")
    if game.developer:
        fields["developer"] = game.developer
    if game.publisher:
        fields["publisher"] = game.publisher
    if game.genres:
        fields["genre"] = ", ".join(game.genres)
    if game.rating is not None:
        try:
            # Arcadarr ratings are 0-100; EmulationStation's are 0.0-1.0.
            fields["rating"] = f"{max(0.0, min(1.0, float(game.rating) / 100.0)):.4f}"
        except (TypeError, ValueError):
            pass
    if game.cover_url:
        fields["image"] = game.cover_url
    # Provider text sometimes arrives HTML-escaped ("&#39;"); store plain
    # text and let the XML writer do the escaping.
    return {k: html.unescape(v) for k, v in fields.items()}


def _rel_path(file_path: str, rom_dir: Path | None) -> str | None:
    """``./name`` relative to ``rom_dir``; just the file name when no ROM
    folder is known; None when the file lives outside the ROM folder."""
    p = Path(file_path)
    if rom_dir is None:
        return f"./{p.name}"
    try:
        rel = p.resolve().relative_to(rom_dir.resolve())
    except (ValueError, OSError):
        return None
    return "./" + rel.as_posix()


def _entries(s: Session, platform: Platform, rom_dir: Path | None) -> list[tuple[str, dict[str, str]]]:
    out = []
    for game, edition in _best_editions(s, platform):
        rel = _rel_path(edition.file_path, rom_dir)
        if rel is not None:
            out.append((rel, _fields(game)))
    return out


def _set_fields(el: ET.Element, fields: dict[str, str]) -> None:
    # Only tags Arcadarr has a value for are touched; a field it lacks
    # keeps whatever the front-end scraped.
    for tag in OWNED_TAGS:
        if tag not in fields:
            continue
        child = el.find(tag)
        if child is None:
            child = ET.SubElement(el, tag)
        child.text = fields[tag]


def _build_tree(entries: list[tuple[str, dict[str, str]]], existing: ET.Element | None) -> ET.Element:
    root = existing if existing is not None else ET.Element("gameList")
    by_path: dict[str, ET.Element] = {}
    for el in root.findall("game"):
        path = (el.findtext("path") or "").strip()
        if path:
            by_path[_norm(path)] = el
    for rel, fields in entries:
        el = by_path.get(_norm(rel))
        if el is None:
            el = ET.SubElement(root, "game")
            ET.SubElement(el, "path").text = rel
        _set_fields(el, fields)
    return root


def _norm(path: str) -> str:
    path = path.replace("\\", "/")
    return path if path.startswith("./") else "./" + path.lstrip("/")


def _serialise(root: ET.Element) -> str:
    ET.indent(root, space="\t")
    if len(root) == 0:
        root.text = "\n"  # <gameList></gameList>, not <gameList />
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def render(s: Session, platform: Platform, rom_dir: Path | None = None) -> str:
    """The gamelist.xml text for ``platform``. With ``rom_dir`` the paths
    are relative to it (and games outside it are left out); without it
    every path is just the ROM's file name."""
    return _serialise(_build_tree(_entries(s, platform, rom_dir), None))


def rom_dir_for(platform: Platform) -> Path | None:
    library = settings.library_dir
    folder = (platform.folder_name or "").strip()
    if library is None or not folder:
        return None
    return Path(library) / folder


def target_for(platform: Platform) -> Path | None:
    folder = (platform.folder_name or "").strip()
    if not folder:
        return None
    directory = str(runtime_config.get_with_fallback(DIRECTORY_KEY) or "").strip()
    if directory:
        return Path(directory) / folder / "gamelist.xml"
    rom_dir = rom_dir_for(platform)
    return rom_dir / "gamelist.xml" if rom_dir is not None else None


def _places(s: Session, platform: Platform) -> list[tuple[Path, Path]] | dict:
    """(ROM folder, gamelist path) for each library folder that holds this
    system: folder 1 always, and any other folder with a folder for the
    system. Read-only and unreachable folders are left out (never written
    to). With ``gamelist.directory`` set there is one gamelist per system,
    for folder 1, as before."""
    from . import library_folders

    folder = (platform.folder_name or "").strip()
    rom_dir, target = rom_dir_for(platform), target_for(platform)
    if rom_dir is None or target is None or not folder:
        return {
            "ok": False,
            "platform": platform.slug,
            "error": tr("No library folder is set for this platform"),
        }
    if str(runtime_config.get_with_fallback(DIRECTORY_KEY) or "").strip():
        return [(rom_dir, target)]
    state = library_folders.state(s)
    out: list[tuple[Path, Path]] = []
    for f in state.folders:
        root = library_folders.path_of(f)
        if root is None or f.read_only or f.id in state.offline_ids:
            continue
        here = root / folder
        if f.id == library_folders.MAIN_ID or here.is_dir():
            out.append((here, here / "gamelist.xml"))
    if not out:
        return {
            "ok": False,
            "platform": platform.slug,
            "error": tr("The library folder for this system is read-only or can't be reached"),
        }
    return out


@busy_work("gamelist.xml")
def write_platform(s: Session, platform: Platform) -> dict:
    """Write (merge) the gamelist for one platform, one per library folder
    that holds it. Never raises."""
    places = _places(s, platform)
    if isinstance(places, dict):
        return places
    results = [_write_one(s, platform, rom_dir, target) for rom_dir, target in places]
    if len(results) == 1:
        return results[0]
    return {
        "ok": all(r.get("ok") for r in results),
        "platform": platform.slug,
        "path": results[0].get("path"),
        "games": sum(r.get("games", 0) for r in results),
        "error": next((r["error"] for r in results if r.get("error")), None),
        "folders": results,
    }


def _write_one(s: Session, platform: Platform, rom_dir: Path, target: Path) -> dict:
    try:
        existing = None
        if target.exists():
            try:
                # Someone else may have written this one (EmulationStation, a
                # scraper), so it's checked as an import is first.
                safe_files.check_xml(target)
                # (checked just above: no DOCTYPE or entity, so no entity
                # bomb or outside file; size and nesting limited)
                # nosemgrep: python.lang.security.use-defused-xml-parse.use-defused-xml-parse
                existing = ET.parse(target).getroot()
            except safe_files.UnsafeFile as e:
                return {
                    "ok": False,
                    "platform": platform.slug,
                    "path": str(target),
                    "error": tr("The existing gamelist.xml was left alone: {e}", e=e),
                }
            except ET.ParseError as e:
                log.warning("gamelist %s doesn't parse: %s", target, e)
                return {
                    "ok": False,
                    "platform": platform.slug,
                    "path": str(target),
                    "error": tr("The existing gamelist.xml doesn't parse, so it was left alone"),
                }
            if existing.tag != "gameList":
                return {
                    "ok": False,
                    "platform": platform.slug,
                    "path": str(target),
                    "error": tr("The existing file isn't a gameList, so it was left alone"),
                }
        entries = _entries(s, platform, rom_dir)
        text = _serialise(_build_tree(entries, existing))
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        part.write_text(text, encoding="utf-8")
        os.replace(part, target)
        return {"ok": True, "platform": platform.slug, "path": str(target), "games": len(entries)}
    except OSError as e:
        log.warning("gamelist %s: %s", target, e)
        return {
            "ok": False,
            "platform": platform.slug,
            "path": str(target),
            "error": tr(
                "Couldn't read or write {path}. Check that Arcadarr may write to that folder.", path=target
            ),
        }


def write_all(s: Session) -> list[dict]:
    """Write the gamelist of every platform that has at least one ROM."""
    platforms = s.scalars(
        select(Platform)
        .where(Platform.id.in_(select(Game.platform_id).join(Edition)))
        .order_by(Platform.slug)
    ).all()
    return [write_platform(s, p) for p in platforms]


def after_import(s: Session, platform: Platform) -> dict:
    """The post-import hook: write this platform's gamelist when the
    operator turned it on. Failures are logged and never block an import."""
    if not auto_write_enabled():
        return {"skipped": True, "reason": "not enabled"}
    result = write_platform(s, platform)
    if not result.get("ok"):
        log.warning("gamelist write for %s failed: %s", platform.slug, result.get("error"))
    return result
