"""Quality profiles — CRUD.

A profile defines region preference, size guards, the "must be
verified" flag, the upgrade cutoff, and reject/prefer regex. Exactly
one profile is the default; promoting another demotes the previous
default. Deleting the default is refused while another profile exists.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import QualityProfile
from ..words import tr
from .schemas import QualityProfileCreate, QualityProfileOut, QualityProfilePatch

router = APIRouter(prefix="/api/quality", tags=["quality"])


def _session():
    with SessionLocal() as s:
        yield s


def _ensure_single_default(s: Session, marked: QualityProfile) -> None:
    """When ``marked.is_default`` is True, demote every other row."""
    if not marked.is_default:
        return
    others = s.scalars(select(QualityProfile).where(QualityProfile.id != marked.id)).all()
    for o in others:
        o.is_default = False


@router.get("", response_model=list[QualityProfileOut])
def list_profiles(s: Session = Depends(_session)) -> list[QualityProfileOut]:
    rows = s.scalars(select(QualityProfile).order_by(QualityProfile.id)).all()
    return [QualityProfileOut.model_validate(r) for r in rows]


@router.get("/{profile_id}", response_model=QualityProfileOut)
def get_profile(profile_id: int, s: Session = Depends(_session)) -> QualityProfileOut:
    row = s.get(QualityProfile, profile_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Profile not found"))
    return QualityProfileOut.model_validate(row)


@router.post("", response_model=QualityProfileOut, status_code=201)
def create_profile(payload: QualityProfileCreate, s: Session = Depends(_session)) -> QualityProfileOut:
    # Reject duplicate names up front for a friendlier 400 than IntegrityError.
    if s.scalar(select(QualityProfile).where(QualityProfile.name == payload.name)) is not None:
        raise HTTPException(status_code=409, detail=tr("Profile name already in use"))

    row = QualityProfile(**payload.model_dump())
    s.add(row)
    s.flush()
    _ensure_single_default(s, row)
    s.commit()
    s.refresh(row)
    return QualityProfileOut.model_validate(row)


@router.patch("/{profile_id}", response_model=QualityProfileOut)
def patch_profile(
    profile_id: int,
    payload: QualityProfilePatch,
    s: Session = Depends(_session),
) -> QualityProfileOut:
    row = s.get(QualityProfile, profile_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Profile not found"))

    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] != row.name:
        clash = s.scalar(
            select(QualityProfile)
            .where(QualityProfile.name == data["name"])
            .where(QualityProfile.id != profile_id)
        )
        if clash is not None:
            raise HTTPException(status_code=409, detail=tr("Profile name already in use"))

    for key, value in data.items():
        setattr(row, key, value)

    _ensure_single_default(s, row)
    s.commit()
    s.refresh(row)
    return QualityProfileOut.model_validate(row)


@router.delete("/{profile_id}", status_code=204)
def delete_profile(profile_id: int, s: Session = Depends(_session)) -> None:
    row = s.get(QualityProfile, profile_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Profile not found"))
    if row.is_default:
        remaining = s.scalar(select(QualityProfile).where(QualityProfile.id != profile_id).limit(1))
        if remaining is not None:
            raise HTTPException(
                status_code=400,
                detail=tr(
                    "Cannot delete the default profile while others exist. Promote another profile first."
                ),
            )
    s.delete(row)
    s.commit()


# ---------- Trash Guides-style presets ----------
#
# Presets live on a sibling router (/api/quality-presets) rather than
# under /api/quality/presets, because /api/quality/{profile_id:int}
# would otherwise eat the /presets path.


from pydantic import BaseModel  # noqa: E402

from ..services import quality_presets  # noqa: E402

presets_router = APIRouter(prefix="/api/quality-presets", tags=["quality"])


class PresetSummary(BaseModel):
    id: str
    name: str
    summary: str


class ApplyPresetIn(BaseModel):
    preset_id: str


@presets_router.get("", response_model=list[PresetSummary])
def list_presets() -> list[PresetSummary]:
    return [
        PresetSummary(id=p["id"], name=tr(p["name"]), summary=tr(p["summary"]))
        for p in quality_presets.PRESETS
    ]


@presets_router.post("/apply", response_model=QualityProfileOut, status_code=201)
def apply_preset(payload: ApplyPresetIn, s: Session = Depends(_session)) -> QualityProfileOut:
    preset = quality_presets.find(payload.preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail=tr("Unknown preset."))
    profile_data = preset["profile"]
    row = s.scalar(select(QualityProfile).where(QualityProfile.name == profile_data["name"]))
    if row is None:
        row = QualityProfile(**profile_data)
        s.add(row)
    else:
        for k, v in profile_data.items():
            setattr(row, k, v)
    s.commit()
    s.refresh(row)
    return QualityProfileOut.model_validate(row)
