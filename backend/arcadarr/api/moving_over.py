"""Games > Import > Move from another app (admins only).

    POST /api/moving-over/esde           a zip of ES-DE's folder, or the folder's path: preview
    GET  /api/moving-over                the running or last move (progress, preview, result)
    POST /api/moving-over/confirm        save the preview {monitor, choices, player}
    POST /api/moving-over/cancel         stop, and delete the uploaded copy
    GET  /api/moving-over/leftovers.csv  what didn't come across
    GET  /api/moving-over/players        RetroCouch players, for play counts
    GET  /api/moving-over/export.json    "Leaving": my games, files, collections, play counts
    GET  /api/moving-over/export.csv     the game list as CSV

Nothing is saved before Confirm, and Confirm takes a backup first.
"""

from __future__ import annotations

import csv
import io
import json
import shutil
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import typed_path
from ..db import SessionLocal
from ..models import Collection, CouchPlay, CouchProfile, Edition, Game, Platform, collection_game
from ..services import library_folders
from ..services import moving_over as mo
from ..services.moving_over import esde, launchbox, romm
from ..services.moving_over.safe_files import UnsafeFile, unpack
from ..words import tr

router = APIRouter(prefix="/api/moving-over", tags=["moving-over"])

MAX_UPLOAD_BYTES = 2 * 1024**3


def _default_rom_dir() -> str | None:
    with SessionLocal() as s:
        main = library_folders.ensure_main(s)
        p = library_folders.path_of(main)
        return str(p) if p else None


async def _save_upload(file: UploadFile, dest: Path) -> Path:
    target = dest / "upload.zip"
    total = 0
    with open(target, "wb") as out:
        while chunk := await file.read(1024 * 1024):
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=tr(
                        "That zip is bigger than 2 GB. Zip only the gamelists and collections folders."
                    ),
                )
            out.write(chunk)
    return target


def _busy(e: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail=str(e))


async def _start(source: str, wanted, read_from, file: UploadFile | None, folder: str | None) -> dict:
    """Preview from an uploaded zip (only ``wanted`` files are unpacked) or
    from a folder Arcadarr can see (read only). ``read_from(root)`` reads."""
    if file is not None and file.filename:
        work = mo.new_work_dir()
        try:
            zipped = await _save_upload(file, work)
        except BaseException:
            shutil.rmtree(work, ignore_errors=True)
            raise

        def reader() -> mo.Read:
            out = work / "files"
            unpack(zipped, out, wanted)
            zipped.unlink(missing_ok=True)
            return read_from(out)

        try:
            return mo.start_preview(source, reader, work_dir=work)
        except mo.Busy as e:
            raise _busy(e) from e
    path = typed_path.typed(folder)
    # (Admin only: the admin names the other app's folder, anywhere on the disk;
    # it is only read, never written.)
    # codeql[py/path-injection]
    if not (folder or "").strip() or not path.is_dir():
        raise HTTPException(
            status_code=400,
            detail=tr("Upload a zip of {source}'s folder, or give that folder's path.", source=source),
        )
    try:
        return mo.start_preview(source, lambda: read_from(path))
    except mo.Busy as e:
        raise _busy(e) from e


def _clean(value: str | None) -> str | None:
    """A typed folder as it was typed (another app's may be a Windows path),
    or None when empty. NotAPath (a 400) for a NUL."""
    text = (value or "").strip()
    if text:
        typed_path.typed(text)
    return text or None


# The zip's own limit (MAX_UPLOAD_BYTES) answers first, in its own words.
@router.post("/esde", max_body_size=MAX_UPLOAD_BYTES + 1024 * 1024)
async def from_esde(
    file: UploadFile | None = File(None),
    folder: str | None = Form(None),
    rom_dir: str | None = Form(None),
    their_rom_dir: str | None = Form(None),
) -> dict:
    """Preview a move from ES-DE. ``rom_dir`` is the ROM folder as Arcadarr
    sees it (library folder 1 when empty); ``their_rom_dir`` as ES-DE had
    it, for full paths."""
    roms = _clean(rom_dir) or _default_rom_dir()
    theirs = _clean(their_rom_dir)
    return await _start(
        esde.SOURCE,
        esde.wanted,
        lambda root: esde.read(root, rom_dir=roms, their_rom_dir=theirs),
        file,
        folder,
    )


@router.post("/launchbox", max_body_size=MAX_UPLOAD_BYTES + 1024 * 1024)
async def from_launchbox(
    file: UploadFile | None = File(None),
    folder: str | None = Form(None),
    launchbox_dir: str | None = Form(None),
    rom_dir: str | None = Form(None),
    their_rom_dir: str | None = Form(None),
) -> dict:
    """Preview a move from LaunchBox (a zip of its Data folder, or the
    folder). ``launchbox_dir``: the LaunchBox folder as Arcadarr sees it,
    for relative paths (the folder given, when it's mounted). For full
    paths, ``their_rom_dir`` (D:\\ROMs) becomes ``rom_dir``."""
    lb = _clean(launchbox_dir) or (_clean(folder) if not (file and file.filename) else None)
    roms = _clean(rom_dir) or _default_rom_dir()
    theirs = _clean(their_rom_dir)
    return await _start(
        launchbox.SOURCE,
        launchbox.wanted,
        lambda root: launchbox.read(root, launchbox_dir=lb, rom_dir=roms, their_rom_dir=theirs),
        file,
        folder,
    )


class RommIn(BaseModel):
    address: str = Field(min_length=1, max_length=512)
    # Used for this one read: never saved, logged or shown.
    token: str = Field(min_length=1, max_length=4096)
    rom_dir: str | None = Field(default=None, max_length=1024)


@router.post("/romm")
def from_romm(payload: RommIn) -> dict:
    """Preview a move from RomM through its API. ``rom_dir`` is RomM's
    library folder as Arcadarr sees it (library folder 1 when empty)."""
    try:
        address = romm.check_address(payload.address)
    except romm.RommError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    token = payload.token.strip()
    roms = _clean(payload.rom_dir) or _default_rom_dir()

    def reader() -> mo.Read:
        try:
            return romm.read(address, token, rom_dir=roms)
        except Exception as e:  # noqa: BLE001 - the token never reaches a message
            raise romm.RommError(str(e).replace(token, "…")) from None

    try:
        return mo.start_preview(romm.SOURCE, reader)
    except mo.Busy as e:
        raise _busy(e) from e


@router.get("")
def current() -> dict:
    return {"job": mo.state()}


class ConfirmIn(BaseModel):
    monitor: bool = False
    # "choose one" rows: their key → a game id, "new" or "skip"
    choices: dict[str, int | str] = Field(default_factory=dict)
    # Play counts go to this RetroCouch player: {"id": 3} or {"name": "Sam"}
    player: dict | None = None


# A choice for every "choose one" row of a big library.
@router.post("/confirm", max_body_size=16 * 1024 * 1024)
def confirm(payload: ConfirmIn) -> dict:
    try:
        return {"job": mo.confirm(monitor=payload.monitor, choices=payload.choices, player=payload.player)}
    except mo.Busy as e:
        raise _busy(e) from e


@router.post("/cancel")
def cancel() -> dict:
    return {"job": mo.cancel()}


@router.get("/leftovers.csv")
def leftovers_csv() -> Response:
    job = mo.state() or {}
    body = mo.leftovers_csv(job.get("leftovers") or [])
    return Response(
        body,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="didnt-come-across.csv"'},
    )


@router.get("/players")
def players() -> dict:
    with SessionLocal() as s:
        return {
            "players": [
                {"id": p.id, "name": p.name}
                for p in s.scalars(select(CouchProfile).order_by(CouchProfile.name))
            ]
        }


# ---- leaving ------------------------------------------------------------------


def _export() -> list[dict]:
    with SessionLocal() as s:
        platforms = {p.id: p for p in s.scalars(select(Platform))}
        colls = {c.id: c.name for c in s.scalars(select(Collection))}
        in_coll: dict[int, list[str]] = {}
        for cid, gid in s.execute(select(collection_game.c.collection_id, collection_game.c.game_id)):
            in_coll.setdefault(gid, []).append(colls.get(cid, ""))
        files: dict[int, list[Edition]] = {}
        for e in s.scalars(select(Edition)):
            files.setdefault(e.game_id, []).append(e)
        profiles = {p.id: p.name for p in s.scalars(select(CouchProfile))}
        plays: dict[int, list[dict]] = {}
        for p in s.scalars(select(CouchPlay)):
            plays.setdefault(p.game_id, []).append(
                {
                    "player": profiles.get(p.profile_id, ""),
                    "play_count": p.play_count,
                    "seconds_played": p.seconds_played,
                    "last_played": p.last_played_at.isoformat() if p.last_played_at else None,
                }
            )
        out = []
        for g in s.scalars(select(Game).order_by(Game.title)):
            eds = files.get(g.id, [])
            out.append(
                {
                    "platform": platforms[g.platform_id].slug if g.platform_id in platforms else "",
                    "name": g.title,
                    "mark": "own" if eds else "want",
                    "region": eds[0].region if eds else "",
                    "igdb_id": g.igdb_id,
                    "monitored": bool(g.monitored),
                    "files": [
                        {"path": e.file_path, "size": e.file_size, "sha1": e.verification_hash} for e in eds
                    ],
                    "collections": sorted(in_coll.get(g.id, [])),
                    "favourite": mo.FAVOURITES in in_coll.get(g.id, []),
                    "plays": plays.get(g.id, []),
                }
            )
        return out


@router.get("/export.json")
def export_json() -> Response:
    body = json.dumps({"app": "Arcadarr", "games": _export()}, indent=1, ensure_ascii=False)
    return Response(
        body,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="arcadarr-my-games.json"'},
    )


@router.get("/export.csv")
def export_csv() -> Response:
    from ..csvsafe import spreadsheet_row

    buf = io.StringIO()
    w = csv.writer(buf)
    # The first five are The Vault's CSV columns, so it reads this back.
    w.writerow(
        [
            "platform",
            "name",
            "mark",
            "region",
            "igdb_id",
            "file_path",
            "collections",
            "favourite",
            "play_count",
            "last_played",
        ]
    )
    for g in _export():
        count = max((p["play_count"] for p in g["plays"]), default=0)
        last = max((p["last_played"] or "" for p in g["plays"]), default="")
        w.writerow(
            spreadsheet_row([
                g["platform"], g["name"], g["mark"], g["region"], g["igdb_id"] or "",
                g["files"][0]["path"] if g["files"] else "", "; ".join(g["collections"]),
                "yes" if g["favourite"] else "", count or "", last,
            ])
        )  # fmt: skip
    return Response(
        buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="arcadarr-my-games.csv"'},
    )


__all__ = ["router", "UnsafeFile"]
