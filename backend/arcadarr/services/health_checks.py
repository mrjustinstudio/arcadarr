"""Health checks for System > Status, like the *arr apps' health list.

Each check is ``{"id", "name", "status", "message"}`` where status is
"ok", "warn" (works, but look at it), "fail" (something is broken) or
"info". Cheap checks run on every call: database, disk, library, folder
permissions, indexer definitions and recent indexer failures, whether an
indexer and a download client are set up, the last import-list run, and a
new version. Checks that need the network (Prowlarr and each download
client) are cached for ``LIVE_TTL_SECONDS``; ``run(refresh=True)`` redoes
them.

``health_loop`` runs every check every ``LOOP_SECONDS`` and sends the
``health_issue`` notification for a check that newly fails (once, until it
recovers).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import threading
import time
from pathlib import Path

from .. import outside_json, runtime_config
from ..config import settings
from ..words import keep, tr, tr_n

log = logging.getLogger(__name__)

LIVE_TTL_SECONDS = 15 * 60
LOOP_SECONDS = 30 * 60
LOW_DISK_BYTES = 1_073_741_824
NOTIFIED_KEY = "health.notified"

_live_cache: dict[str, tuple[float, list[dict]]] = {}
_lock = threading.Lock()


def _check(cid: str, name: str, status: str, message: str) -> dict:
    return {"id": cid, "name": name, "status": status, "message": message}


class _Later:
    """Words for a cached check: kept in English with their values, and put
    in the language of each request that reads the cache."""

    def __init__(self, text: str, **values: str) -> None:
        self.text, self.values = text, values

    def __str__(self) -> str:
        return tr(self.text, **self.values)


def _in_language(check: dict) -> dict:
    return {k: str(v) if isinstance(v, _Later) else v for k, v in check.items()}


# ---------- cheap checks ----------


def _database() -> dict:
    from sqlalchemy import text

    from ..db import SessionLocal

    try:
        with SessionLocal() as s:
            s.execute(text("SELECT 1"))
        runtime_config.set_value("_health_ping", "1")
        return _check("database", tr("Database"), "ok", tr("Readable and writable."))
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        return _check("database", tr("Database"), "fail", tr("Can't write to the database: {exc}", exc=exc))


def _disk() -> dict:
    target = settings.library_dir or settings.data_dir
    try:
        free = shutil.disk_usage(target).free
    except OSError as exc:
        return _check(
            "disk_space",
            tr("Disk space"),
            "warn",
            tr("Can't read free space for {target}: {exc}", target=target, exc=exc),
        )
    gb = free / 1_073_741_824
    if free < LOW_DISK_BYTES:
        return _check(
            "disk_space",
            tr("Disk space"),
            "fail",
            tr("Only {gb} GB free on {target}.", gb=f"{gb:.1f}", target=target),
        )
    return _check(
        "disk_space", tr("Disk space"), "ok", tr("{gb} GB free on {target}.", gb=f"{gb:,.0f}", target=target)
    )


def _library_folders() -> list[dict]:
    """A warning for each library folder that can't be reached; for the
    extra ones also low space, and that Arcadarr can't write there while it
    files imports. Folder 1's space and writing are _disk and
    library_dir.health (which allows a read-only in-place library)."""
    from ..db import SessionLocal
    from . import library_dir, library_folders

    out = []
    with SessionLocal() as s:
        state = library_folders.state(s)
        for f in state.folders:
            if f.id in state.checking_ids:
                continue  # a drive waking up: no warning yet
            if f.id in state.offline_ids:
                out.append(
                    _check(
                        f"library_folder_{f.id}",
                        tr("Library folder “{name}”", name=f.name),
                        "warn",
                        tr(
                            "Can't reach {path}. Its games aren't counted as missing and "
                            "nothing is downloaded for them until it's back. "
                            "Check that the drive or share is mounted.",
                            path=library_folders.path_of(f),
                        ),
                    )
                )
                continue
            # Folder 1's writing and space are the library checks above
            # (library_dir.health, _disk). An in-place library files
            # nothing, so a folder it can't write to is fine then.
            if f.id == library_folders.MAIN_ID:
                continue
            if not f.read_only and library_dir.organizes() and library_folders.writable(f) is False:
                out.append(
                    _check(
                        f"library_folder_{f.id}_read_only",
                        tr("Library folder “{name}”", name=f.name),
                        "warn",
                        tr(
                            "Arcadarr can't write to {path}, so new games can't go there. "
                            "If it's mounted read-only (Docker :ro), mount it read-write, or mark the folder "
                            "read-only in Settings > Library Folders.",
                            path=library_folders.path_of(f),
                        ),
                    )
                )
                continue
            free, _total = library_folders.space(f)
            if free is not None and free < LOW_DISK_BYTES and not f.read_only:
                out.append(
                    _check(
                        f"library_folder_{f.id}",
                        tr("Library folder “{name}”", name=f.name),
                        "fail",
                        tr(
                            "Only {gb} GB free in {path}.",
                            gb=f"{free / 1_073_741_824:.1f}",
                            path=library_folders.path_of(f),
                        ),
                    )
                )
    return out


def _library() -> dict:
    from . import library_dir

    h = library_dir.health()
    status = "ok" if h["ok"] else "fail"
    return _check("library", tr("Library folder"), status, h["message"])


def _writable(path: Path) -> bool:
    return path.is_dir() and os.access(path, os.W_OK)


def _folders() -> list[dict]:
    out = []
    data = settings.data_dir
    if _writable(data):
        out.append(_check("data_folder", tr("Data folder"), "ok", tr("{data} is writable.", data=data)))
    else:
        out.append(
            _check(
                "data_folder",
                tr("Data folder"),
                "fail",
                tr(
                    "Arcadarr can't write to {data} (database, covers, backups). "
                    "Fix its owner or permissions (PUID/PGID in Docker).",
                    data=data,
                ),
            )
        )
    from .. import config

    if config.data_dir_source == "legacy":
        out.append(
            _check(
                "data_folder_location",
                tr("Data folder location"),
                "info",
                tr(
                    "Using ./data in the folder Arcadarr started from ({data}). It only works "
                    "when Arcadarr starts from that folder: set ARCADARR_DATA_DIR to it, or move it to "
                    "{folder}.",
                    data=data.resolve(),
                    folder=config.user_data_dir(),
                ),
            )
        )
    backups = settings.backups_dir
    if backups.exists() and not _writable(backups):
        out.append(
            _check(
                "backups_folder",
                tr("Backups folder"),
                "fail",
                tr("Arcadarr can't write to {backups}.", backups=backups),
            )
        )
    recycle = runtime_config.get_with_fallback("library.recycle_bin", None)
    if recycle:
        p = Path(str(recycle))
        if not _writable(p):
            out.append(
                _check(
                    "recycle_bin",
                    tr("Recycle bin"),
                    "fail",
                    tr(
                        "The recycle bin {p} is missing or not writable, "
                        "so upgrades can't move replaced files there.",
                        p=p,
                    ),
                )
            )
    return out


def _indexers() -> list[dict]:
    from sqlalchemy import select

    from ..db import SessionLocal
    from ..indexers.prowlarr import ProwlarrIndexer
    from ..models import IndexerHealth
    from . import indexer_registry

    out = []
    have_cardigann = bool(indexer_registry.cardigann_definitions())
    if ProwlarrIndexer.from_config() is None and not have_cardigann:
        out.append(
            _check(
                "indexers",
                tr("Indexers"),
                "warn",
                tr("No indexer is set up, so Arcadarr can't search for games. Settings > Indexers."),
            )
        )
    errors = indexer_registry.cardigann_errors()
    if errors:
        names = ", ".join(Path(p).name for p, _ in errors[:5])
        out.append(
            _check(
                "indexer_definitions",
                tr("Indexer definitions"),
                "warn",
                tr_n(
                    len(errors),
                    "{n} indexer definition didn't load: {names}.",
                    "{n} indexer definitions didn't load: {names}.",
                    names=names,
                ),
            )
        )
    with SessionLocal() as s:
        failing = [
            r.name
            for r in s.scalars(select(IndexerHealth)).all()
            if r.last_fail_at and (r.last_success_at is None or r.last_fail_at > r.last_success_at)
        ]
    if failing:
        out.append(
            _check(
                "indexer_failures",
                tr("Indexer failures"),
                "warn",
                tr("The last search failed on: {names}.", names=", ".join(sorted(failing)[:5])),
            )
        )
    return out


def _download_clients_configured() -> list[dict]:
    from .. import download

    if not download.configured_clients():
        return [
            _check(
                "download_clients",
                tr("Download clients"),
                "warn",
                tr("No download client is set up, so grabs can't start. Settings > Download Clients."),
            )
        ]
    return []


def _import_lists() -> list[dict]:
    from . import loop_status

    last = loop_status.last_run("import_lists")
    if last is None or last.ok:
        return []
    errors = [r for r in (last.detail or {}).get("results", []) if not r.get("ok")]
    if errors:
        text = "; ".join(f"{r.get('label') or r.get('list')}: {r.get('error')}" for r in errors[:3])
    else:
        text = last.message or "failed"
    return [
        _check(
            "import_lists",
            tr("Import lists"),
            "warn",
            tr("The last import-list run had errors: {text_}", text_=text),
        )
    ]


def _update() -> list[dict]:
    from . import update_check

    st = update_check.state()
    if st["update_available"]:
        return [
            _check(
                "update",
                tr("Updates"),
                "info",
                tr("Arcadarr {version} is available.", version=st["latest"].lstrip("v")),
            )
        ]
    return []


# ---------- live checks (network, cached) ----------


def _live() -> list[dict]:
    from .. import download
    from ..indexers.prowlarr import ProwlarrIndexer

    out = []
    pw = ProwlarrIndexer.from_config()
    if pw is not None:
        try:
            ok, msg = pw.test_connection()
        except Exception as exc:  # noqa: BLE001
            ok, msg = False, str(exc)
        message = msg if ok else _Later(keep("Can't reach Prowlarr: {msg}"), msg=msg)
        out.append(_check("prowlarr", "Prowlarr", "ok" if ok else "fail", message))
    for name, client in download.configured_clients().items():
        try:
            ok, msg = client.test_connection()
        except Exception as exc:  # noqa: BLE001
            ok, msg = False, str(exc)
        out.append(
            _check(
                f"download_client.{name}",
                _Later(keep("Download client: {name}"), name=name),
                "ok" if ok else "fail",
                msg if ok else _Later(keep("Can't reach {name}: {msg}"), name=name, msg=msg),
            )
        )
    return out


def _live_cached(refresh: bool) -> list[dict]:
    """The network checks, at most every LIVE_TTL_SECONDS. The cache keeps
    their words in English; each request gets them in its own language."""
    with _lock:
        hit = _live_cache.get("live")
        if hit and not refresh and time.time() - hit[0] < LIVE_TTL_SECONDS:
            return [_in_language(c) for c in hit[1]]
    result = _live()
    with _lock:
        _live_cache["live"] = (time.time(), result)
    return [_in_language(c) for c in result]


def clear_cache() -> None:
    with _lock:
        _live_cache.clear()


def _sign_in() -> list[dict]:
    """ "No sign-in on this network" makes everyone at home an admin, so
    with several people signing in their roles mean nothing there."""
    from .. import security
    from ..db import SessionLocal
    from ..users import count_users

    if not security.is_local_bypass():
        return []
    with SessionLocal() as s:
        if count_users(s) < 2:
            return []
    return [
        _check(
            "local_bypass_roles",
            tr("Sign-in at home"),
            "warn",
            tr(
                "“No sign-in on this network” is on, so anyone on your home network is an admin, "
                "whatever their role. Turn it off in Settings > Security (or on Settings > Users)."
            ),
        )
    ]


def run(*, refresh: bool = False, live: bool = True) -> list[dict]:
    checks = [_database(), _disk(), _library(), *_folders()]
    for fn in (_library_folders, _sign_in, _indexers, _download_clients_configured, _import_lists, _update):
        try:
            checks.extend(fn())
        except Exception as exc:  # noqa: BLE001 - one broken check mustn't hide the rest
            log.warning("health check %s failed: %s", fn.__name__, exc)
    if live:
        checks.extend(_live_cached(refresh))
    return checks


def summary(checks: list[dict]) -> str:
    if any(c["status"] == "fail" for c in checks):
        return "fail"
    if any(c["status"] == "warn" for c in checks):
        return "warn"
    return "ok"


# ---------- notifications ----------


def notify_new_failures(checks: list[dict]) -> list[str]:
    """Send ``health_issue`` for each check that fails now and didn't when
    last notified. Returns the ids notified."""
    failing = {c["id"]: c for c in checks if c["status"] == "fail"}
    try:
        before = set(outside_json.loads(runtime_config.get_with_fallback(NOTIFIED_KEY, None) or "[]"))
    except (TypeError, ValueError):
        before = set()
    new = [cid for cid in failing if cid not in before]
    if set(failing) != before:
        runtime_config.set_value(NOTIFIED_KEY, json.dumps(sorted(failing)))
    if new:
        from . import notifications

        for cid in new:
            c = failing[cid]
            notifications.emit("health_issue", title=c["name"], check=cid, reason=c["message"])
    return new


async def health_loop() -> None:
    from . import loop_status

    # Give the app a minute to settle before the first round.
    loop_status.schedule_next("health", time.time() + 60)
    await asyncio.sleep(60)
    while True:
        started = time.time()
        try:
            checks = await asyncio.to_thread(run, refresh=True)
            new = await asyncio.to_thread(notify_new_failures, checks)
            failing = [c["name"] for c in checks if c["status"] == "fail"]
            loop_status.record_run(
                "health",
                started_at=started,
                ok=not failing,
                message=("failing: " + ", ".join(failing)) if failing else "all checks ok",
                detail={"notified": new},
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            loop_status.record_run("health", ok=False, message=str(exc))
        loop_status.schedule_next("health", time.time() + LOOP_SECONDS)
        await asyncio.sleep(LOOP_SECONDS)
