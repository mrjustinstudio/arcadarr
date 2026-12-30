"""Auto-monitor rules. Discovery loop applies them to flag matching games."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import MonitorRule
from ..words import tr
from .schemas import refuse_null

router = APIRouter(prefix="/api/monitor-rules", tags=["monitor-rules"])

KINDS = {"developer", "publisher", "genre", "franchise"}


def _session():
    with SessionLocal() as s:
        yield s


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    kind: str = Field(max_length=32)
    value: str = Field(min_length=1, max_length=255)
    platform_slug: str | None = Field(default=None, max_length=64)
    enabled: bool = True


class RulePatch(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    kind: str | None = Field(default=None, max_length=32)
    value: str | None = Field(default=None, max_length=255)
    platform_slug: str | None = Field(default=None, max_length=64)
    enabled: bool | None = None

    _not_null = field_validator("name", "kind", "value", "enabled")(refuse_null)


class RuleOut(BaseModel):
    id: int
    name: str
    kind: str = Field(max_length=32)
    value: str
    platform_slug: str | None = None
    enabled: bool


def _validate(kind: str | None) -> None:
    if kind is not None and kind not in KINDS:
        raise HTTPException(status_code=400, detail=tr("kind must be one of {value}", value=sorted(KINDS)))


@router.get("", response_model=list[RuleOut])
def list_rules(s: Session = Depends(_session)) -> list[RuleOut]:
    rows = s.scalars(select(MonitorRule).order_by(MonitorRule.name)).all()
    return [RuleOut.model_validate(r, from_attributes=True) for r in rows]


@router.post("", response_model=RuleOut, status_code=201)
def create_rule(payload: RuleIn, s: Session = Depends(_session)) -> RuleOut:
    _validate(payload.kind)
    if s.scalar(select(MonitorRule).where(MonitorRule.name == payload.name)):
        raise HTTPException(status_code=409, detail=tr("Rule with that name exists."))
    row = MonitorRule(**payload.model_dump())
    s.add(row)
    s.commit()
    s.refresh(row)
    return RuleOut.model_validate(row, from_attributes=True)


@router.patch("/{rule_id}", response_model=RuleOut)
def patch_rule(rule_id: int, payload: RulePatch, s: Session = Depends(_session)) -> RuleOut:
    row = s.get(MonitorRule, rule_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    data = payload.model_dump(exclude_unset=True)
    if "kind" in data:
        _validate(data["kind"])
    for key, value in data.items():
        setattr(row, key, value)
    s.commit()
    s.refresh(row)
    return RuleOut.model_validate(row, from_attributes=True)


@router.delete("/{rule_id}", status_code=204)
def delete_rule(rule_id: int, s: Session = Depends(_session)) -> None:
    row = s.get(MonitorRule, rule_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    s.delete(row)
    s.commit()


def candidate_matches_rule(candidate, rule: MonitorRule) -> bool:
    """Used by ``services.discovery`` when sweeping. Loose string match
    on whichever field corresponds to the rule kind."""
    if rule.platform_slug and (candidate.platform_slug or "") != rule.platform_slug:
        return False
    target = rule.value.casefold()
    if rule.kind == "developer":
        return target in (candidate.developer or "").casefold()
    if rule.kind == "publisher":
        return target in (candidate.publisher or "").casefold()
    if rule.kind == "genre":
        # Genres are usually a list inside candidate.raw; conservative
        # default is to match against any list field.
        raw = getattr(candidate, "raw", {}) or {}
        genres = raw.get("genres") or []
        return any(target in str(g).casefold() for g in genres)
    if rule.kind == "franchise":
        raw = getattr(candidate, "raw", {}) or {}
        franchises = raw.get("franchises") or raw.get("franchise") or []
        if isinstance(franchises, (str, int)):
            return target == str(franchises).casefold()
        return any(target in str(f).casefold() for f in franchises)
    return False
