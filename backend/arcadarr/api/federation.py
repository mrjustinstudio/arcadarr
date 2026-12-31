"""Federated indexer discovery endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services import federation as svc

router = APIRouter(prefix="/api/federation", tags=["federation"])


class RegistryUrlIn(BaseModel):
    url: str = Field(max_length=2048)


@router.get("/registry-url")
def get_registry_url() -> dict:
    return {"url": svc.get_registry_url(), "default": svc.DEFAULT_REGISTRY_URL}


@router.put("/registry-url")
def update_registry_url(payload: RegistryUrlIn) -> dict:
    try:
        svc.set_registry_url(payload.url)
    except svc.BadRegistryAddress as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"url": svc.get_registry_url()}


@router.get("/indexers")
def list_indexers() -> dict:
    try:
        entries = svc.fetch_registry()
    except svc.RegistrySetting as e:
        # Nothing was asked of a registry, so not a 502: a setting is missing
        # or isn't a web address.
        raise HTTPException(status_code=409, detail=str(e)) from e
    except svc.FederationError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return {"indexers": [e.to_dict() for e in entries]}


@router.post("/indexers/{entry_id}/install")
def install(entry_id: str) -> dict:
    try:
        return svc.install(entry_id)
    except svc.FederationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/indexers/{entry_id}")
def uninstall(entry_id: str) -> dict:
    try:
        return svc.uninstall(entry_id)
    except svc.FederationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
