"""Library health audit.

Walks every Edition and flags issues:

- ``missing`` — file_path no longer exists
- ``size_mismatch`` — file size on disk differs from what we recorded
- ``newly_verifiable`` — edition is currently unverified, but a dat
  file we have loaded now hashes the file as a known dump
- ``newly_bad_dump`` — dat file flags it as a bad dump

Issues land in a new ``LibraryAuditIssue`` table for the UI; a summary
is also emitted as a notification + bus event for live operators.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from sqlalchemy import select

from .. import verification
from ..db import SessionLocal
from ..models import (
    Edition,
    Game,
    LibraryAuditIssue,
    VerificationStatus,
    _utcnow,
)
from . import events as events_bus
from . import library_folders
from . import notifications as notify_service

REVERIFY_MAX_BYTES = 4 * 1024 * 1024 * 1024  # 4 GB — skip re-verify on bigger files


def run_library_audit(*, batch_size: int = 5000, reverify_max_bytes: int = REVERIFY_MAX_BYTES) -> dict:
    """Single audit pass. Returns per-issue counts.

    Re-verification reads the entire file to recompute its SHA-1.
    For very large media (PS2 / Wii ISOs are 4-8 GB) we skip the
    re-verify step to keep the audit predictable, and rely on size +
    presence checks alone. ``verify_rom`` already streams the read in
    1 MB chunks so memory is bounded regardless of file size.
    """
    summary = {
        "checked": 0,
        "missing": 0,
        "size_mismatch": 0,
        "newly_verifiable": 0,
        "newly_bad_dump": 0,
        "skipped_reverify_too_large": 0,
        "skipped_folder_offline": 0,
    }
    indexes = verification.loaded_dats()

    with SessionLocal() as s:
        # Wipe the previous run's open issues so the table reflects
        # current state. The LibraryAuditIssue rows are diagnostic, not
        # historical — keep those in /api/history if you want them.
        s.query(LibraryAuditIssue).delete()

        editions = s.scalars(select(Edition).limit(batch_size)).all()
        summary["checked"] = len(editions)
        # A folder that can't be reached (the other NAS is off) says nothing
        # about its files: they're never reported missing.
        folders = library_folders.state(s)

        for edition in editions:
            issue: tuple[str, str] | None = None
            path = Path(edition.file_path)
            if folders.offline_path(path):
                summary["skipped_folder_offline"] += 1
                continue
            if not path.exists():
                issue = ("missing", "ROM file missing on disk")
            else:
                size = path.stat().st_size
                if edition.file_size and size != edition.file_size:
                    issue = (
                        "size_mismatch",
                        f"on-disk size {size} differs from recorded {edition.file_size}",
                    )
                elif (
                    edition.verification_status == VerificationStatus.UNVERIFIED
                    and indexes
                    and size > reverify_max_bytes
                ):
                    summary["skipped_reverify_too_large"] += 1
                elif edition.verification_status == VerificationStatus.UNVERIFIED and indexes:
                    # Re-verify the file against the current dat cache.
                    result = verification.verify_rom(path, indexes=indexes)
                    if result.status == VerificationStatus.BAD_DUMP:
                        issue = ("newly_bad_dump", "Dat file now flags this as a bad dump")
                        edition.verification_status = result.status
                        edition.verification_hash = result.sha1
                    elif result.status in (
                        VerificationStatus.VERIFIED_NOINTRO,
                        VerificationStatus.VERIFIED_REDUMP,
                    ):
                        issue = (
                            "newly_verifiable",
                            f"Now verified by {result.dat_source}",
                        )
                        edition.verification_status = result.status
                        edition.verification_hash = result.sha1

            if issue is None:
                continue
            kind, detail = issue
            summary[kind] += 1
            game = s.get(Game, edition.game_id)
            s.add(
                LibraryAuditIssue(
                    edition_id=edition.id,
                    game_id=edition.game_id,
                    game_title=game.title if game else None,
                    kind=kind,
                    detail=detail,
                    file_path=edition.file_path,
                )
            )

        s.commit()

    if summary["missing"] or summary["newly_bad_dump"]:
        notify_service.emit(
            "library_audit_alert",
            summary=(f"{summary['missing']} missing, {summary['newly_bad_dump']} newly-flagged bad dumps"),
            **{k: v for k, v in summary.items() if k != "checked"},
        )
    events_bus.publish("library_audit", **summary)
    return summary


def auto_fix(*, dry_run: bool = True) -> dict:
    """Apply best-effort fixes to issues found by the most recent audit.

    Actions taken:

    - ``missing`` — delete the orphan Edition row. The on-disk file is
      already gone; the Edition is just a stale pointer.
    - ``size_mismatch`` — recompute and store the on-disk size so the
      next audit doesn't keep flagging it. (We trust the file: the
      operator may have repacked / re-extracted it.)
    - ``newly_bad_dump`` — already updated verification_status during
      the audit; nothing to fix here, just acknowledged.
    - ``newly_verifiable`` — same: dat verification persisted on the
      audit pass.

    After deleting orphans we leave the Game row untouched. A
    follow-up sweep / rescan will re-grab if monitored, which is the
    desired behaviour for a library where the file was lost.
    """
    summary = {
        "considered": 0,
        "deleted_orphans": 0,
        "fixed_size": 0,
        "acknowledged": 0,
        "errors": 0,
        "skipped_folder_offline": 0,
        "dry_run": dry_run,
    }

    with SessionLocal() as s:
        issues = s.scalars(select(LibraryAuditIssue)).all()
        summary["considered"] = len(issues)
        folders = library_folders.state(s)

        # Tracks editions we've decided to delete in this pass. We
        # need this because LibraryAuditIssue.edition_id is an FK to
        # edition.id; on Postgres the FK is enforced eagerly, so we
        # must remove the issue rows BEFORE deleting their referenced
        # editions. SQLite tolerates either order.
        editions_to_delete: list[int] = []

        for issue in issues:
            try:
                if issue.kind == "missing":
                    edition = s.get(Edition, issue.edition_id)
                    if edition is None:
                        continue
                    if folders.offline_path(edition.file_path) or Path(edition.file_path).exists():
                        # Its folder can't be reached now, or the file is back:
                        # not missing, so the edition stays.
                        summary["skipped_folder_offline"] += 1
                        continue
                    if not dry_run:
                        editions_to_delete.append(edition.id)
                    summary["deleted_orphans"] += 1
                elif issue.kind == "size_mismatch":
                    edition = s.get(Edition, issue.edition_id)
                    if edition is None or not edition.file_path:
                        continue
                    p = Path(edition.file_path)
                    if not p.exists():
                        continue
                    if not dry_run:
                        edition.file_size = p.stat().st_size
                    summary["fixed_size"] += 1
                else:
                    summary["acknowledged"] += 1
            except Exception:  # never let one bad row abort the whole run
                summary["errors"] += 1
                continue

        if not dry_run:
            # Drop the resolved audit-issue rows first so the FK to
            # edition.id is no longer constraining.
            for issue in issues:
                if issue.kind in ("missing", "size_mismatch"):
                    s.delete(issue)
            s.flush()

            # Now delete the orphan editions.
            for eid in editions_to_delete:
                edition = s.get(Edition, eid)
                if edition is not None:
                    s.delete(edition)
            s.commit()
        else:
            s.rollback()

    events_bus.publish("library_audit_fix", **summary)
    return summary


def list_open_issues(limit: int = 500) -> list[dict]:
    with SessionLocal() as s:
        rows = s.scalars(
            select(LibraryAuditIssue).order_by(LibraryAuditIssue.created_at.desc()).limit(limit)
        ).all()
        return [
            {
                "id": r.id,
                "edition_id": r.edition_id,
                "game_id": r.game_id,
                "game_title": r.game_title,
                "kind": r.kind,
                "detail": r.detail,
                "file_path": r.file_path,
                "created_at": r.created_at,
            }
            for r in rows
        ]


async def library_audit_loop() -> None:
    from . import intervals, loop_status

    while True:
        try:
            if intervals.is_enabled("library_audit"):
                started = time.time()
                summary = await asyncio.to_thread(run_library_audit)
                loop_status.record_run(
                    "library_audit",
                    started_at=started,
                    ok=True,
                    message=(f"checked {summary['checked']} · {summary['missing']} missing"),
                    detail=summary,
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            loop_status.record_run("library_audit", ok=False, message=str(e))

        delay = intervals.get_interval("library_audit")
        loop_status.schedule_next("library_audit", time.time() + delay)
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise


# Suppress unused-name warnings for module-side helpers.
_ = _utcnow
