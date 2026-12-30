"""System > Backups: list, back up now, download, delete, restore.

A backup holds every setting, API keys and passwords included, so the
endpoints sit behind sign-in like the rest of the API. Restore always takes
a fresh backup of the current database first (services/backup.py).
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..services import backup
from ..words import tr

router = APIRouter(prefix="/api/system/backups", tags=["system"])

# An upload bigger than this isn't an Arcadarr backup worth reading into memory.
MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024


class RestoreIn(BaseModel):
    confirm: bool = False
    passphrase: str | None = None


def _overview() -> dict:
    from .. import runtime_config

    return {
        "backups": backup.list_backups(),
        "keep": backup.KEEP,
        "encrypting": bool(runtime_config.get_with_fallback(backup.PASSPHRASE_KEY)),
        "webhook": bool(runtime_config.get_with_fallback(backup.WEBHOOK_URL_KEY)),
        "external_database": backup.external_database(),
    }


@router.get("")
def list_backups() -> dict:
    return _overview()


@router.post("")
async def back_up_now() -> dict:
    summary = await asyncio.to_thread(backup.run_backup)
    if summary.get("skipped"):
        raise HTTPException(
            status_code=400,
            detail=(
                tr(
                    "Backups cover the built-in SQLite database only. "
                    "Use your database's own tools (pg_dump)."
                )
                if summary.get("skip_reason") == "external database"
                else tr("There's no database to back up yet.")
            ),
        )
    return {"summary": summary, **_overview()}


@router.get("/{name}/download")
def download(name: str) -> FileResponse:
    path = backup.find(name)
    if path is None:
        raise HTTPException(status_code=404, detail=tr("No such backup."))
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")


@router.delete("/{name}")
def delete(name: str) -> dict:
    if not backup.delete(name):
        raise HTTPException(status_code=404, detail=tr("No such backup."))
    return _overview()


def _need_confirm(confirm: bool) -> None:
    if not confirm:
        raise HTTPException(
            status_code=400,
            detail=tr("Restoring replaces everything in Arcadarr. Send confirm: true to go ahead."),
        )


async def _restore(blob: bytes, passphrase: str | None) -> dict:
    try:
        result = await asyncio.to_thread(backup.restore_bytes, blob, passphrase or None)
    except backup.RestoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**result, **_overview()}


@router.post("/{name}/restore")
async def restore_listed(name: str, payload: RestoreIn) -> dict:
    _need_confirm(payload.confirm)
    path = backup.find(name)
    if path is None:
        raise HTTPException(status_code=404, detail=tr("No such backup."))
    return await _restore(path.read_bytes(), payload.passphrase)


# The file's own limit (MAX_UPLOAD_BYTES) answers first, in its own words.
@router.post("/restore-upload", max_body_size=MAX_UPLOAD_BYTES + 1024 * 1024)
async def restore_upload(
    file: UploadFile = File(...),
    confirm: bool = Form(False),
    passphrase: str | None = Form(None),
) -> dict:
    _need_confirm(confirm)
    blob = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(blob) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=tr("That file is too big to be an Arcadarr backup."))
    return await _restore(blob, passphrase)
