"""B20 endpoints — capability probe + on-demand patch apply.

The Settings UI hits ``/api/processing/capabilities`` to render which
archive formats and compression backends are available on this host.
``/api/editions/{id}/apply-patch`` applies a stored ``patch`` companion
to the edition's ROM and writes the result alongside it.
"""

from __future__ import annotations

from pathlib import Path, PurePath

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import CompanionFile, Edition, Game, Platform
from ..organize import archives, compression
from ..organize.patching import PatchError, apply_patch_file, detect_format
from ..services import launch as launch_service
from ..words import tr

router = APIRouter(tags=["processing"])


def _session():
    with SessionLocal() as s:
        yield s


# ---------- Capabilities ----------


@router.get("/api/processing/capabilities")
def capabilities() -> dict:
    return {
        "archives": archives.capabilities(),
        "compression": compression.available_tools(),
        "patching": {"ips": True, "ups": True, "bps": True},
    }


# ---------- Patch apply ----------


class ApplyPatchIn(BaseModel):
    companion_id: int
    expected_sha1: str | None = None
    output_name: str | None = None  # default: derived from source stem


class ApplyPatchOut(BaseModel):
    output_path: str
    output_size: int
    output_sha1: str
    format: str


@router.post("/api/editions/{edition_id}/apply-patch", response_model=ApplyPatchOut)
def apply_patch(
    edition_id: int,
    payload: ApplyPatchIn,
    s: Session = Depends(_session),
) -> ApplyPatchOut:
    edition = s.get(Edition, edition_id)
    if edition is None:
        raise HTTPException(status_code=404, detail=tr("Edition not found"))

    companion = s.get(CompanionFile, payload.companion_id)
    if companion is None:
        raise HTTPException(status_code=404, detail=tr("Companion file not found"))
    if companion.kind != "patch":
        raise HTTPException(
            status_code=400,
            detail=tr("Companion file is not a patch (kind != 'patch')."),
        )
    if companion.game_id != edition.game_id:
        raise HTTPException(
            status_code=400,
            detail=tr("Patch belongs to a different game than this edition."),
        )

    source = Path(edition.file_path)
    patch_path = Path(companion.file_path)
    if not source.exists():
        raise HTTPException(status_code=410, detail=tr("Source ROM missing on disk."))
    if not patch_path.exists():
        raise HTTPException(status_code=410, detail=tr("Patch file missing on disk."))

    try:
        fmt = detect_format(patch_path.read_bytes())
    except PatchError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    out_name = (payload.output_name or "").strip() or f"{source.stem} (patched).{source.suffix.lstrip('.')}"
    # A plain file name beside the ROM: no folder in it (so nothing lands
    # outside the ROM's folder), and never the ROM itself.
    if (
        out_name in (".", "..")
        or any(c in out_name for c in "/\\\0")
        or len(out_name) > 255
        or out_name == source.name
    ):
        raise HTTPException(
            status_code=400,
            detail=tr("Name the patched file with a plain file name, not a folder or the ROM's own name."),
        )
    if PurePath(out_name).name != out_name or PurePath(out_name).drive:  # "C:x" on Windows
        raise HTTPException(
            status_code=400,
            detail=tr("Name the patched file with a plain file name, not a folder or the ROM's own name."),
        )
    output_path = source.parent / out_name

    try:
        result = apply_patch_file(
            source,
            patch_path,
            output_path,
            expected_sha1=payload.expected_sha1,
        )
    except PatchError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    return ApplyPatchOut(
        output_path=result["output_path"],
        output_size=result["output_size"],
        output_sha1=result["output_sha1"],
        format=fmt,
    )


# ---------- launch command ----------


class LaunchCommandOut(BaseModel):
    template: str
    command: str
    tokens: dict[str, str]


@router.get("/api/editions/{edition_id}/launch-command", response_model=LaunchCommandOut)
def get_launch_command(
    edition_id: int,
    s: Session = Depends(_session),
) -> LaunchCommandOut:
    """Resolve the platform's launch-command template against this
    edition's file path, title, and platform metadata. Arcadarr never
    executes the result — the UI just shows it for the operator to
    copy / pipe / wire into a desktop launcher of their choosing."""
    edition = s.get(Edition, edition_id)
    if edition is None:
        raise HTTPException(status_code=404, detail=tr("Edition not found"))
    game = s.get(Game, edition.game_id)
    if game is None:
        raise HTTPException(status_code=404, detail=tr("Edition's game is missing"))
    platform = s.get(Platform, game.platform_id)
    if platform is None:
        raise HTTPException(status_code=404, detail=tr("Edition's platform is missing"))
    if not platform.launch_command:
        raise HTTPException(
            status_code=400,
            detail=(
                tr(
                    "No launch command configured for this platform. Set one in "
                    "Settings → Platforms (or Platforms → edit) using tokens like "
                    "{file}, {title}, {platform_folder}."
                )
            ),
        )

    context = launch_service.context_for(edition, game, platform)
    rendered = launch_service.render_template(platform.launch_command, context)
    return LaunchCommandOut(
        template=platform.launch_command,
        command=rendered,
        tokens=context,
    )
