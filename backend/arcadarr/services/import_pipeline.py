"""The canonical per-file import unit of work.

Pipeline order matches CLAUDE.md:

1. Identify ROM file (handled by callers / ``_pick_rom_file``)
2. Hash + verify against No-Intro / Redump dat files
3. Score the prospective edition
4. Upgrade gate — refuse if a current edition has a higher or equal score
5. Organise via ``render_path`` — hardlink (copy fallback for cross-fs)
6. Persist Edition row pointing at the organised location
7. Recompute Game.status (deferred to caller after commit)
8. Emit ``imported`` / ``import_failed`` / ``bad_dump_detected``

Move is never used — hardlink preserves seeding. Upgrades replace the
old Edition only after the new copy succeeds.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import runtime_config, verification
from ..config import settings
from ..models import (
    Edition,
    EditionSource,
    Game,
    Grab,
    GrabStatus,
    Platform,
    QualityProfile,
    VerificationStatus,
)
from ..organize.rename import render_path, tokens_for
from ..words import tr
from . import events as events_bus
from . import notifications as notify_service
from .lifecycle import busy_work
from .quality import score_edition

log = logging.getLogger(__name__)

REGION_PAT = re.compile(r"\b(USA|Europe|Japan|World|EU|JP|UK)\b", re.IGNORECASE)
REVISION_PAT = re.compile(r"\b(Rev [A-Z0-9]+|v[\d.]+)\b", re.IGNORECASE)

LIBRARY_TEMPLATE_KEY = "library.template"


# ---------- ROM matching helpers ----------


def normalize_title(name: str) -> str:
    """Strip extension, parenthetical/bracketed metadata, dots, dashes."""
    stem = Path(name).stem
    stem = re.sub(r"\(.*?\)", "", stem)
    stem = re.sub(r"\[.*?\]", "", stem)
    stem = re.sub(r"[._-]+", " ", stem)
    return " ".join(stem.split())


def platform_extension_map(s: Session) -> dict[str, Platform]:
    out: dict[str, Platform] = {}
    for p in s.scalars(select(Platform)).all():
        for ext in p.rom_extensions or []:
            out.setdefault(ext.lower(), p)
    return out


def match_game(title: str, platform_id: int, s: Session) -> Game | None:
    games = s.scalars(select(Game).where(Game.platform_id == platform_id)).all()
    best: tuple[float, Game] | None = None
    norm_title = title.casefold()
    for g in games:
        score = SequenceMatcher(None, norm_title, g.title.casefold()).ratio()
        if best is None or score > best[0]:
            best = (score, g)
    if best is None or best[0] < 0.6:
        return None
    return best[1]


def _extract_region(name: str) -> str:
    m = REGION_PAT.search(name)
    if not m:
        return "Unknown"
    region = m.group(1).upper()
    if region == "EU":
        return "Europe"
    if region == "JP":
        return "Japan"
    if region == "UK":
        return "Europe"
    return region


def _extract_revision(name: str) -> str | None:
    m = REVISION_PAT.search(name)
    return m.group(1) if m else None


# ---------- profile resolution ----------


def _resolve_profile(s: Session, game: Game) -> QualityProfile | None:
    """Pick the QualityProfile that applies to ``game``. Mirrors
    grab_sweep._resolve_profile but local for clarity."""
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


# ---------- organize ----------


class OutsideLibrary(OSError):
    """A rendered destination that isn't strictly inside its library folder."""


def _inside(root: Path, path: Path) -> bool:
    """``path`` is strictly inside ``root`` (both made absolute the same way)."""
    return path != root and root in path.parents


@dataclass
class OrganizeResult:
    target: Path
    method: str  # "hardlink" | "copy" | "in-place"


def _organise(s: Session, src: Path, *, game: Game, platform: Platform, edition: Edition) -> OrganizeResult:
    """Hardlink (or copy) the source ROM into the configured library
    layout, inside the game's library folder (services/library_folders:
    the game's choice, its system's, the default, then folder 1).
    Returns the absolute destination path.

    When no library_dir is configured the file stays where it landed
    and the Edition just records its current path. Raises OfflineFolder
    when the folder can't be reached: the import waits, and is never
    written somewhere else."""
    from . import library_dir as library_dir_service
    from . import library_folders

    if settings.library_dir is None or not library_dir_service.organizes():
        return OrganizeResult(target=src, method="in-place")
    folder = library_folders.target_for(s, game)
    library_dir = library_folders.path_of(folder)
    if library_dir is None:
        return OrganizeResult(target=src, method="in-place")
    if not library_folders.online(folder, s):
        raise library_folders.OfflineFolder(
            tr(
                "The library folder “{name}” can't be reached, so {title} waits until it's back.",
                name=folder.name,
                title=game.title,
            )
        )
    if library_folders.writable(folder) is False:
        # Only folder 1 gets here (target_for skips other folders that can't
        # be written): wait, like an offline folder, rather than fail.
        raise library_folders.OfflineFolder(
            tr(
                "Arcadarr can't write to the library folder “{name}”, so {title} waits. Mount it read-write, "
                "or turn off Settings > Maintenance > Library > File imports into the library.",
                name=folder.name,
                title=game.title,
            )
        )

    template = runtime_config.get_with_fallback(LIBRARY_TEMPLATE_KEY)
    rel = render_path(
        template if template else None,
        tokens_for(game=game, platform=platform, edition=edition, src=src),
    )
    dst = (library_dir / rel).resolve()
    # The written path, not the resolved one: a system folder that is a
    # link to another drive is the owner's choice. Only what the template
    # and metadata add must stay inside (dots-only parts are "_" already).
    if not _inside(Path(os.path.abspath(library_dir)), Path(os.path.abspath(Path(library_dir) / rel))):
        raise OutsideLibrary(tr("{rel} isn't inside the library folder", rel=rel))
    dst.parent.mkdir(parents=True, exist_ok=True)

    if dst.exists():
        try:
            if dst.samefile(src):
                return OrganizeResult(target=dst, method="in-place")
        except OSError:
            pass
        # Different file at the destination — operator collision. Append a
        # disambiguating suffix rather than overwrite.
        dst = _disambiguate(dst)

    # Try hardlink first (instant, preserves seeding); fall back to
    # copy on cross-filesystem.
    try:
        os.link(src, dst)
        return OrganizeResult(target=dst, method="hardlink")
    except OSError:
        shutil.copy2(src, dst)
        return OrganizeResult(target=dst, method="copy")


def _disambiguate(dst: Path) -> Path:
    """Return a non-existing path next to ``dst`` by appending ``-2``,
    ``-3``, … to the stem."""
    n = 2
    while True:
        candidate = dst.with_name(f"{dst.stem}-{n}{dst.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


# ---------- main entry ----------


@busy_work("import")
def import_path(
    s: Session,
    fp: Path,
    *,
    game: Game | None = None,
    source: EditionSource = EditionSource.MANUAL,
) -> Edition | None:
    """Hash, verify, score, organize, and record one file as an Edition.

    Returns the new edition or ``None`` when no game match could be
    found, or when an existing edition outscores the new one (upgrade
    refused). Caller commits the session.
    """
    ext_map = platform_extension_map(s)
    platform = ext_map.get(fp.suffix.lower())
    if platform is None:
        return None

    if game is None:
        title = normalize_title(fp.name)
        game = match_game(title, platform.id, s)
        if game is None:
            return None

    v = verification.verify_rom(fp)
    region = _extract_region(fp.name)
    revision = _extract_revision(fp.name)

    # Build the staged edition (not yet attached) so we can score it
    # against the profile before committing to the upgrade.
    profile = _resolve_profile(s, game)
    staged = Edition(
        game_id=game.id,
        file_path=str(fp),
        file_size=fp.stat().st_size,
        region=region,
        revision=revision,
        verification_status=v.status,
        verification_hash=v.sha1,
        source=source,
    )
    new_score = score_edition(staged, profile) if profile is not None else 0
    staged.quality_score = new_score

    existing = s.scalars(select(Edition).where(Edition.game_id == game.id)).all()
    incumbent: Edition | None = None
    incumbent_score = -1
    for e in existing:
        if e.quality_score >= incumbent_score:
            incumbent = e
            incumbent_score = e.quality_score

    if incumbent is not None and new_score <= incumbent_score:
        notify_service.emit(
            "import_failed",
            title=game.title,
            platform=platform.slug,
            reason=f"Existing edition outscores ({incumbent_score} ≥ {new_score})",
        )
        return None

    try:
        organised = _organise(s, fp, game=game, platform=platform, edition=staged)
    except OutsideLibrary as e:
        log.warning("import refused: %s", e)
        notify_service.emit("import_failed", title=game.title, platform=platform.slug, reason=str(e))
        return None
    staged.file_path = str(organised.target)
    s.add(staged)

    if incumbent is not None:
        # Upgrade succeeded — drop the older edition row. Its file goes to
        # the recycle bin when one is set (Settings > Maintenance);
        # otherwise it is left in place, as before.
        old_path = incumbent.file_path
        s.delete(incumbent)
        from . import library_folders

        folders = library_folders.state(s) if old_path else None
        if folders is not None and (folders.read_only_path(old_path) or folders.offline_path(old_path)):
            # Never touched in a read-only or unreachable folder: the old
            # file stays where it is.
            log.info("Upgrade left the old file %s in place (read-only or offline folder)", old_path)
        elif old_path:
            from ..organize import recycle

            try:
                recycle.recycle(
                    old_path,
                    f"replaced by an upgrade ({incumbent_score} -> {new_score}) for {game.title}",
                    keep={Path(organised.target)},
                )
            except OSError as e:
                log.warning("Upgrade kept the old file %s: could not recycle it: %s", old_path, e)

    if v.status == VerificationStatus.BAD_DUMP:
        notify_service.emit(
            "bad_dump_detected",
            title=game.title,
            platform=platform.slug,
            sha1=v.sha1,
            matched_title=v.matched_title,
        )
        events_bus.publish(
            "bad_dump_detected",
            game_id=game.id,
            title=game.title,
            platform=platform.slug,
        )
    else:
        upgrade_ctx = {"old_score": incumbent_score} if incumbent is not None else {}
        notify_service.emit(
            "upgraded" if incumbent is not None else "imported",
            title=game.title,
            platform=platform.slug,
            region=region,
            verification=v.status.value if hasattr(v.status, "value") else str(v.status),
            quality_score=new_score,
            organize_method=organised.method,
            **upgrade_ctx,
        )
        events_bus.publish(
            "imported",
            game_id=game.id,
            title=game.title,
            platform=platform.slug,
            region=region,
        )
        # Tickle the post-import trigger file (e.g. for Steam ROM
        # Manager / EmuDeck watchers). No-op when the operator hasn't
        # configured a path. Failures are logged into the summary
        # but never block the import.
        from . import post_import_hook

        post_import_hook.write(
            game_title=game.title,
            platform_slug=platform.slug,
            file_path=str(organised.target),
        )
        # Refresh the platform's EmulationStation / ES-DE gamelist when
        # the operator turned that on. Never blocks the import.
        from . import gamelist

        try:
            gamelist.after_import(s, platform)
        except Exception:  # noqa: BLE001 - a gamelist must never fail an import
            log.exception("gamelist refresh after import failed")
    return staged


def import_grab(s: Session, grab: Grab, content_path: Path) -> Edition | None:
    """Import a Grab's downloaded content."""
    rom = _pick_rom_file(content_path, s)
    if rom is None:
        grab.status = GrabStatus.FAILED
        grab.failure_reason = "No ROM-shaped file found in download"
        notify_service.emit(
            "import_failed",
            grab_id=grab.id,
            reason="No ROM-shaped file in download",
        )
        return None

    edition = import_path(
        s,
        rom,
        game=s.get(Game, grab.game_id),
        source=EditionSource.AUTO,
    )
    if edition is None:
        grab.status = GrabStatus.FAILED
        grab.failure_reason = "Could not match downloaded ROM to a Game"
        notify_service.emit(
            "import_failed",
            grab_id=grab.id,
            reason="Could not match ROM to a Game (or upgrade refused)",
        )
        return None

    grab.status = GrabStatus.IMPORTED
    return edition


def _linked(path: Path, root: Path) -> bool:
    """``path`` or a folder between it and ``root`` is a link."""
    p = path
    while p != root and p != p.parent:
        if p.is_symlink():
            return True
        p = p.parent
    return False


def _pick_rom_file(content_path: Path, s: Session) -> Path | None:
    if not content_path.exists():
        return None
    ext_map = platform_extension_map(s)
    candidates = (
        [content_path]
        if content_path.is_file()
        # Links are skipped: one could point anywhere on the machine.
        else [p for p in content_path.rglob("*") if p.is_file() and not _linked(p, content_path)]
    )

    best: tuple[int, Path] | None = None
    for fp in candidates:
        if fp.suffix.lower() not in ext_map:
            continue
        size = fp.stat().st_size
        if best is None or size > best[0]:
            best = (size, fp)
    if best is not None:
        return best[1]

    # No direct ROM. If the download is (or contains) an archive whose
    # extension isn't itself a recognised ROM extension (e.g. MAME's
    # .zip, which should pass through as-is), extract and re-scan.
    from ..organize import archives

    archive_candidates: list[Path] = []
    for fp in candidates:
        if fp.suffix.lower() in ext_map:
            continue
        if archives.is_archive(fp):
            archive_candidates.append(fp)
    archive_candidates.sort(key=lambda p: p.stat().st_size, reverse=True)

    for archive in archive_candidates:
        target = archive.parent / f".extracted-{archive.stem}"
        from . import library_folders

        if target.exists() and not target.is_symlink() and not library_folders.holds_a_library_folder(target):
            shutil.rmtree(target, ignore_errors=True)
        result = archives.extract(archive, target)
        if not result.ok:
            continue
        for fp in result.files:
            if fp.suffix.lower() not in ext_map:
                continue
            size = fp.stat().st_size
            if best is None or size > best[0]:
                best = (size, fp)
        if best is not None:
            return best[1]

    return None
