"""Notification channel control surface.

- ``GET /api/notifications`` — list channels with configured state
- ``POST /api/notifications/test/{name}`` — credential check
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import notifications, runtime_config
from ..words import tr
from .schemas import TestConnectionResult
from .settings import TestValues, test_overrides

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


class ChannelStatus(BaseModel):
    name: str
    configured: bool


@router.get("", response_model=list[ChannelStatus])
def list_channels() -> list[ChannelStatus]:
    configured = {c.name for c in notifications.configured_channels()}
    return [ChannelStatus(name=name, configured=name in configured) for name in notifications.CHANNELS.keys()]


@router.post("/test/{name}", response_model=TestConnectionResult)
def test_channel(name: str, payload: TestValues | None = None) -> TestConnectionResult:
    """Sends a test with the values in the body (the form, saved or not)."""
    if name not in notifications.CHANNELS:
        raise HTTPException(status_code=404, detail=tr("Unknown channel: {name}", name=name))
    cls = notifications.CHANNELS[name]
    with runtime_config.overriding(test_overrides(payload)):
        instance = cls.from_config()
        if instance is None:
            return TestConnectionResult(ok=False, message=tr("{name} is not configured.", name=name))
        ok, msg = instance.test()
    return TestConnectionResult(ok=ok, message=msg)
