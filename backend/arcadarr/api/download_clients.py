"""Download client control surface.

- ``GET  /api/download-clients`` — list each client + configured/active state
- ``POST /api/download-clients/test/{name}`` — credential check
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import download
from .schemas import TestConnectionResult

router = APIRouter(prefix="/api/download-clients", tags=["download-clients"])


class ClientStatus(BaseModel):
    name: str
    configured: bool
    active: bool


@router.get("", response_model=list[ClientStatus])
def list_clients() -> list[ClientStatus]:
    configured = download.configured_clients()
    active = download.get_active_client()
    active_name = active.name if active is not None else None
    return [
        ClientStatus(
            name=name,
            configured=name in configured,
            active=(name == active_name),
        )
        for name in download.CLIENTS.keys()
    ]


@router.post("/test/{name}", response_model=TestConnectionResult)
def test(name: str) -> TestConnectionResult:
    if name not in download.CLIENTS:
        raise HTTPException(status_code=404, detail=f"Unknown client: {name}")
    cls = download.CLIENTS[name]
    instance = cls.from_config()
    if instance is None:
        return TestConnectionResult(ok=False, message=f"{name} is not configured.")
    ok, msg = instance.test_connection()
    return TestConnectionResult(ok=ok, message=msg)
