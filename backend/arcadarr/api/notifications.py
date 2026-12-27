"""Notification channel control surface.

- ``GET /api/notifications`` — list channels with configured state
- ``POST /api/notifications/test/{name}`` — credential check
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import notifications
from .schemas import TestConnectionResult

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


class ChannelStatus(BaseModel):
    name: str
    configured: bool


@router.get("", response_model=list[ChannelStatus])
def list_channels() -> list[ChannelStatus]:
    configured = {c.name for c in notifications.configured_channels()}
    return [ChannelStatus(name=name, configured=name in configured) for name in notifications.CHANNELS.keys()]


@router.post("/test/{name}", response_model=TestConnectionResult)
def test_channel(name: str) -> TestConnectionResult:
    if name not in notifications.CHANNELS:
        raise HTTPException(status_code=404, detail=f"Unknown channel: {name}")
    cls = notifications.CHANNELS[name]
    instance = cls.from_config()
    if instance is None:
        return TestConnectionResult(ok=False, message=f"{name} is not configured.")
    ok, msg = instance.test()
    return TestConnectionResult(ok=ok, message=msg)
