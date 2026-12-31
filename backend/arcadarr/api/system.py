"""System status, dat-file management, loop control."""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import runtime_config, verification
from ..config import settings
from ..services import intervals, loop_status, wizard
from ..words import tr

router = APIRouter(prefix="/api/system", tags=["system"])


class DatInfo(BaseModel):
    source: str
    name: str
    version: str | None = None
    path: str | None = None
    entry_count: int


class LoopRunOut(BaseModel):
    started_at: float
    finished_at: float
    ok: bool
    message: str | None = None
    detail: dict | None = None


class LoopInfo(BaseModel):
    name: str
    enabled: bool
    interval_seconds: int
    next_run_at: float | None = None
    last_run: LoopRunOut | None = None


# ---------- dats ----------


@router.get("/dats", response_model=list[DatInfo])
def list_dats() -> list[DatInfo]:
    return [
        DatInfo(
            source=idx.source,
            name=idx.name,
            version=idx.version,
            path=idx.path,
            entry_count=idx.entry_count,
        )
        for idx in verification.loaded_dats()
    ]


@router.post("/dats/refresh", response_model=list[DatInfo])
def refresh_dats() -> list[DatInfo]:
    settings.dats_dir.mkdir(parents=True, exist_ok=True)
    verification.load_all_dats(settings.dats_dir)
    return list_dats()


class DatSourceIn(BaseModel):
    # The name becomes the file's name (dat_fetcher._safe_filename) and the
    # column holds 64: a longer one was saved, then the fetch couldn't write
    # or remove its file (Errno 36, Schemathesis Dec 31).
    name: str = Field(min_length=1, max_length=64)
    url: str = Field(min_length=1, max_length=2048)
    classification: str = "unknown"
    auth_header: str | None = Field(default=None, max_length=512)
    enabled: bool = True


class DatSourceOut(BaseModel):
    id: int
    name: str
    url: str
    classification: str
    enabled: bool
    last_fetched_at: str | None = None
    last_status: str | None = None
    last_size_bytes: int | None = None


@router.get("/dats/sources", response_model=list[DatSourceOut])
def list_dat_sources() -> list[DatSourceOut]:
    from sqlalchemy import select

    from ..db import SessionLocal
    from ..models import DatSource

    with SessionLocal() as s:
        rows = s.scalars(select(DatSource).order_by(DatSource.name)).all()
        return [
            DatSourceOut(
                id=r.id,
                name=r.name,
                url=r.url,
                classification=r.classification,
                enabled=r.enabled,
                last_fetched_at=str(r.last_fetched_at) if r.last_fetched_at else None,
                last_status=r.last_status,
                last_size_bytes=r.last_size_bytes,
            )
            for r in rows
        ]


@router.post("/dats/sources", response_model=DatSourceOut, status_code=201)
def create_dat_source(payload: DatSourceIn) -> DatSourceOut:
    from sqlalchemy import select

    from ..db import SessionLocal
    from ..models import DatSource
    from ..services import reach

    if payload.classification not in {"nointro", "redump", "unknown"}:
        raise HTTPException(
            status_code=400,
            detail=tr("classification must be one of nointro / redump / unknown"),
        )
    if not payload.name.strip() or len(payload.name.encode("utf-8")) > 200:
        raise HTTPException(status_code=400, detail=tr("Give the source a shorter name."))
    problem = reach.address_problem(payload.url) or (
        reach.header_problem(payload.auth_header) if payload.auth_header else None
    )
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    with SessionLocal() as s:
        if s.scalar(select(DatSource).where(DatSource.name == payload.name)) is not None:
            raise HTTPException(status_code=409, detail=tr("A source with that name exists."))
        row = DatSource(
            name=payload.name,
            url=payload.url,
            classification=payload.classification,
            auth_header=payload.auth_header,
            enabled=payload.enabled,
        )
        s.add(row)
        s.commit()
        s.refresh(row)
        return DatSourceOut(
            id=row.id,
            name=row.name,
            url=row.url,
            classification=row.classification,
            enabled=row.enabled,
            last_fetched_at=None,
            last_status=None,
            last_size_bytes=None,
        )


@router.delete("/dats/sources/{source_id}", status_code=204)
def delete_dat_source(source_id: int) -> None:
    from ..db import SessionLocal
    from ..models import DatSource

    with SessionLocal() as s:
        row = s.get(DatSource, source_id)
        if row is None:
            raise HTTPException(status_code=404, detail=tr("Source not found"))
        s.delete(row)
        s.commit()


@router.post("/dats/sources/run-now")
def run_dat_fetcher_now() -> dict:
    from ..services.dat_fetcher import run_dat_fetcher

    return run_dat_fetcher()


# The dat's own limit (MAX_DAT_BYTES) answers first, in its own words.
MAX_DAT_BYTES = 200 * 1024 * 1024  # as the dat fetcher's limit


@router.post("/dats/upload", response_model=list[DatInfo], max_body_size=MAX_DAT_BYTES + 1024 * 1024)
async def upload_dat(file: UploadFile = File(...)) -> list[DatInfo]:
    """Accept a single .dat / .xml file and drop it into the dats dir
    alongside whatever's already there. Source classification still
    happens at parse time — for explicit classification put the file
    in a sub-folder named ``no-intro/`` or ``redump/`` afterward."""
    if not file.filename or not file.filename.lower().endswith((".dat", ".xml")):
        raise HTTPException(
            status_code=400,
            detail=tr("It must be a .dat or .xml Logiqx file."),
        )
    settings.dats_dir.mkdir(parents=True, exist_ok=True)
    # Only the name: a path in it (../) would put the file somewhere else.
    name = file.filename.replace("\\", "/").rsplit("/", 1)[-1]
    # A file name is at most 255 bytes, and a NUL or control character can't
    # be in one: those were 500s from the write.
    if len(name.encode("utf-8")) > 200 or any(ord(c) < 32 for c in name):
        raise HTTPException(status_code=400, detail=tr("Give the file a shorter, plain name."))
    target = settings.dats_dir / name
    body = await file.read(MAX_DAT_BYTES + 1)
    if not body:
        raise HTTPException(status_code=400, detail=tr("Empty file."))
    if len(body) > MAX_DAT_BYTES:
        raise HTTPException(
            status_code=413, detail=tr("That file is bigger than 200 MB, too big to be a dat file.")
        )
    target.write_bytes(body)
    verification.load_all_dats(settings.dats_dir)
    return list_dats()


# ---------- loops ----------


KNOWN_LOOPS = [
    "queue_watcher",
    "grab_sweep",
    "discovery",
    "rescan",
    "backup",
    "library_audit",
    "digest",
    "dat_fetcher",
    "import_lists",
]


@router.get("/loops", response_model=list[LoopInfo])
def list_loops() -> list[LoopInfo]:
    out: list[LoopInfo] = []
    for name in KNOWN_LOOPS:
        last = loop_status.last_run(name)
        out.append(
            LoopInfo(
                name=name,
                enabled=intervals.is_enabled(name),
                interval_seconds=intervals.get_interval(name),
                next_run_at=loop_status.next_run(name),
                last_run=(
                    LoopRunOut(
                        started_at=last.started_at,
                        finished_at=last.finished_at,
                        ok=last.ok,
                        message=last.message,
                        detail=last.detail,
                    )
                    if last
                    else None
                ),
            )
        )
    return out


@router.post("/loops/{name}/run", response_model=LoopRunOut)
def trigger_loop(name: str) -> LoopRunOut:
    """Run a loop body once, synchronously, and return the recorded run."""
    if name == "queue_watcher":
        from ..services.queue_watcher import run_queue_watcher

        runner = run_queue_watcher
    elif name == "grab_sweep":
        from ..services.grab_sweep import run_grab_sweep

        runner = run_grab_sweep
    elif name == "discovery":
        from ..services.discovery import run_discovery

        runner = run_discovery
    elif name == "rescan":
        from ..services.rescan import run_rescan

        runner = run_rescan
    elif name == "backup":
        from ..services.backup import run_backup

        runner = run_backup
    elif name == "library_audit":
        from ..services.library_audit import run_library_audit

        runner = run_library_audit
    elif name == "digest":
        from ..services.digest import flush

        runner = flush
    elif name == "dat_fetcher":
        from ..services.dat_fetcher import run_dat_fetcher

        runner = run_dat_fetcher
    elif name == "import_lists":
        from ..import_lists import run_import_lists

        runner = run_import_lists
    else:
        raise HTTPException(status_code=404, detail=tr("Unknown loop: {name}", name=name))

    import time

    started = time.time()
    try:
        summary = runner()
        run = loop_status.record_run(
            name,
            started_at=started,
            ok=True,
            message=_summarise(name, summary),
            detail=summary,
        )
    except Exception as e:
        run = loop_status.record_run(name, started_at=started, ok=False, message=str(e))

    return LoopRunOut(
        started_at=run.started_at,
        finished_at=run.finished_at,
        ok=run.ok,
        message=run.message,
        detail=run.detail,
    )


# ---------- wizard ----------


class WizardPreset(BaseModel):
    id: str
    name: str
    description: str
    template: str


class LibraryDirOut(BaseModel):
    path: str | None = None
    exists: bool = False
    writable: bool = False
    source: str = "none"


class WizardState(BaseModel):
    completed: bool
    completed_at: str | None = None
    library: LibraryDirOut | None = None


class WizardComplete(BaseModel):
    profile_id: str | None = None
    library_root: str | None = None


@router.get("/wizard/presets", response_model=list[WizardPreset])
def wizard_presets() -> list[WizardPreset]:
    return [
        WizardPreset(id=p.id, name=tr(p.name), description=tr(p.description), template=p.template)
        for p in wizard.PROFILES
    ]


@router.get("/wizard/state", response_model=WizardState)
def wizard_state() -> WizardState:
    return WizardState(**wizard.completion_state())


@router.post("/wizard/complete", response_model=WizardState)
def wizard_complete(payload: WizardComplete) -> WizardState:
    if payload.profile_id:
        profile = wizard.get_profile(payload.profile_id)
        if profile is not None and profile.template:
            runtime_config.set_value("library.template", profile.template)
    library = None
    if payload.library_root:
        from ..typed_path import typed

        typed(payload.library_root)  # a NUL is a 400 before anything is saved
        runtime_config.set_value("library.root", payload.library_root)
        from ..services import library_dir

        library = LibraryDirOut(**library_dir.save_from_wizard(payload.library_root))
    state = wizard.mark_complete()
    return WizardState(**state, library=library)


@router.get("/library-dir", response_model=LibraryDirOut)
def library_dir_status() -> LibraryDirOut:
    """The library folder in use, where it came from (ARCADARR_LIBRARY_DIR
    or the setup wizard), and whether Arcadarr can write to it."""
    from ..services import library_dir

    return LibraryDirOut(**library_dir.status())


@router.post("/wizard/reset", response_model=WizardState)
def wizard_reset() -> WizardState:
    return WizardState(**wizard.mark_incomplete())


def _summarise(name: str, summary: dict) -> str:
    if name == "queue_watcher":
        return f"matched {summary.get('matched', 0)}, imported {summary.get('imported', 0)}"
    if name == "grab_sweep":
        return f"grabbed {summary.get('grabbed', 0)} of {summary.get('considered', 0)}"
    if name == "discovery":
        return f"{summary.get('discoveries', 0)} new across {summary.get('platforms', 0)} platforms"
    if name == "rescan":
        return f"refreshed {summary.get('refreshed', 0)} of {summary.get('considered', 0)}"
    if name == "backup":
        from ..services.backup import summary_words

        return summary_words(summary)
    if name == "library_audit":
        return f"checked {summary.get('checked', 0)} · {summary.get('missing', 0)} missing"
    if name == "digest":
        return f"flushed {summary.get('count', 0)}"
    if name == "dat_fetcher":
        return f"fetched {summary.get('fetched', 0)} of {summary.get('considered', 0)}"
    if name == "import_lists":
        return f"added {summary.get('added', 0)} from {summary.get('lists', 0)} lists"
    return ""


@router.get("/audit/issues")
def list_audit_issues() -> dict:
    from ..services.library_audit import list_open_issues

    return {"issues": list_open_issues()}


@router.post("/audit/auto-fix")
def trigger_audit_auto_fix(dry_run: bool = True) -> dict:
    """Apply best-effort fixes for current audit issues.

    Default ``dry_run=True`` reports what *would* be done without
    touching the database. Pass ``dry_run=false`` to actually apply.
    """
    from ..services.library_audit import auto_fix

    return auto_fix(dry_run=dry_run)


# ---------- version ----------
#
# Operators ask "what's actually running on this box?" all the time
# during incident response. Expose it: package version (written once,
# in arcadarr/__init__.py), Python version, server start time, hostname.

import platform as _stdlib_platform  # noqa: E402
import socket as _socket  # noqa: E402
import sys as _sys  # noqa: E402
from datetime import UTC as _UTC  # noqa: E402
from datetime import datetime as _dt  # noqa: E402

_STARTED_AT = _dt.now(_UTC).isoformat(timespec="seconds")


def _package_version() -> str:
    """The version written in ``arcadarr/__init__.py``."""
    from .. import __version__

    return __version__


class VersionOut(BaseModel):
    version: str
    python_version: str
    platform: str
    hostname: str
    started_at: str


@router.get("/status")
def status(refresh: bool = False) -> dict:
    """System > Status: version, database, last backup, next jobs and the
    health checks. ``refresh`` redoes the network checks now."""
    from .. import db, migrations
    from ..config import settings
    from ..services import backup, health_checks, update_check

    checks = health_checks.run(refresh=refresh)
    engine = db.get_engine()
    external = backup.external_database()
    size = None
    if not external and settings.db_path.exists():
        size = settings.db_path.stat().st_size
        for extra in ("-wal",):
            p = settings.db_path.with_name(settings.db_path.name + extra)
            if p.exists():
                size += p.stat().st_size
    backups = backup.list_backups()

    jobs = []
    for name in [*KNOWN_LOOPS, "update_check", "health"]:
        last = loop_status.last_run(name)
        enabled = (
            update_check.is_enabled()
            if name == "update_check"
            else True
            if name == "health"
            else intervals.is_enabled(name)
        )
        jobs.append(
            {
                "name": name,
                "enabled": enabled,
                "next_run_at": loop_status.next_run(name) if enabled else None,
                "last_run_at": last.finished_at if last else None,
                "last_ok": last.ok if last else None,
                "last_message": last.message if last else None,
            }
        )
    jobs.sort(key=lambda j: (j["next_run_at"] is None, j["next_run_at"] or 0))

    return {
        "version": _package_version(),
        "python_version": _sys.version.split()[0],
        "platform": f"{_stdlib_platform.system()} {_stdlib_platform.machine()}",
        "started_at": _STARTED_AT,
        "schema_version": migrations.current_version(engine),
        "latest_schema_version": migrations.latest_version(),
        "database": {
            "kind": engine.dialect.name,
            "size_bytes": size,
            "path": None if external else str(settings.db_path),
        },
        "data_dir": str(settings.data_dir),
        # On Postgres Arcadarr makes none; files still in the folder are
        # copies of the SQLite database from before the move, not of this one.
        "last_backup": None if external else (backups[0] if backups else None),
        "backup_enabled": intervals.is_enabled("backup"),
        "jobs": jobs,
        "health": health_checks.summary(checks),
        "checks": checks,
        "update": update_check.state(),
    }


@router.get("/url-base")
def url_base_state() -> dict:
    """Settings > General: the URL base saved, set by the environment, in
    use now, and whether a restart is needed for the saved one."""
    from .. import url_base

    nxt = url_base.resolve()
    return {
        "saved": url_base.saved(),
        "env": url_base.from_env(),
        "active": url_base.ACTIVE,
        "next": nxt,
        "restart_needed": nxt != url_base.ACTIVE,
    }


@router.get("/update")
def update_state() -> dict:
    """What the daily "new version available" check last found."""
    from ..services import update_check

    return update_check.state()


@router.get("/update/releases")
def update_releases(refresh: bool = False) -> dict:
    """Recent releases and their notes for System > Updates (fetched from
    GitHub only when stale, and never with the update check off)."""
    from ..services import backup, update_check

    # The page says the database is backed up before an upgrade: not so on
    # Postgres, so it says that instead.
    return {**update_check.releases(force=refresh), "external_database": backup.external_database()}


@router.post("/update/check")
def update_check_now() -> dict:
    """Check GitHub now (Settings > About > Check now)."""
    from ..services import update_check

    return update_check.check_now()


@router.get("/version", response_model=VersionOut)
def get_version() -> VersionOut:
    return VersionOut(
        version=_package_version(),
        python_version=_sys.version.split()[0],
        platform=f"{_stdlib_platform.system()} {_stdlib_platform.machine()}",
        hostname=_socket.gethostname(),
        started_at=_STARTED_AT,
    )


# ---- Restart / Shut down (DESIGN-RULES B1.4) -------------------------------


class LifecycleOut(BaseModel):
    can_shut_down: bool
    in_container: bool
    stopping: bool
    busy: list[str]


@router.get("/lifecycle", response_model=LifecycleOut)
def lifecycle_state() -> LifecycleOut:
    """What the account menu may offer. In a container only Restart: the
    container's restart policy would start the app again after a shut-down."""
    from ..services import lifecycle

    return LifecycleOut(
        can_shut_down=lifecycle.can_shut_down(),
        in_container=lifecycle.in_container(),
        stopping=lifecycle.stopping(),
        busy=lifecycle.running(),
    )


_STOP_TASKS: set = set()


def _start_stop(action: str) -> dict:
    import asyncio

    from ..services import events as events_bus
    from ..services import lifecycle

    busy = lifecycle.running()
    events_bus.publish("lifecycle", action=action, busy=", ".join(busy))
    if not lifecycle.stopping():
        task = asyncio.get_running_loop().create_task(lifecycle.stop(action))
        # Keep a reference: the loop only holds tasks weakly.
        _STOP_TASKS.add(task)
        task.add_done_callback(_STOP_TASKS.discard)
    return {"status": "restarting" if action == "restart" else "shutting down", "waiting_for": busy}


@router.post("/restart")
async def restart() -> dict:
    """Restart once running file moves and database writes are done."""
    return _start_stop("restart")


@router.post("/shutdown")
async def shutdown() -> dict:
    """Stop once running work is done. Not in a container (it would only
    start again); stop the container from the host instead."""
    from ..services import lifecycle

    if not lifecycle.can_shut_down():
        raise HTTPException(
            409,
            tr(
                "Arcadarr runs in a container, which starts it again after a shut-down. "
                "Stop the container instead."
            ),
        )
    return _start_stop("shutdown")
