"""Download client control surface.

- ``GET  /api/download-clients`` — list each client + configured/active state
- ``POST /api/download-clients/test/{name}`` — credential check
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import download, runtime_config
from ..words import tr
from .schemas import TestConnectionResult
from .settings import TestValues, test_overrides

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
def test(name: str, payload: TestValues | None = None) -> TestConnectionResult:
    """Checks the values in the body (the form, saved or not), falling
    back to the saved ones for anything not sent."""
    if name not in download.CLIENTS:
        raise HTTPException(status_code=404, detail=tr("Unknown client: {name}", name=name))
    cls = download.CLIENTS[name]
    with runtime_config.overriding(test_overrides(payload)):
        instance = cls.from_config()
        if instance is None:
            return TestConnectionResult(ok=False, message=tr("{name} is not configured.", name=name))
        ok, msg = instance.test_connection()
    return TestConnectionResult(ok=ok, message=msg)
