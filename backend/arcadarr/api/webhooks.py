"""Incoming webhook receivers.

Operators register named webhook receivers in Settings → Integrations.
External systems POST to ``/api/webhooks/incoming/{name}`` with the
matching token (header ``X-Webhook-Token`` or query ``?token=``) and
trigger one of a small set of in-process actions:

- ``run_grab_sweep`` — kick the auto-grab loop once.
- ``run_rescan`` — kick the rescan loop once.
- ``monitor_igdb`` — body ``{"igdb_id": int}``; mark the matching
  game monitored if found.
- ``noop`` — do nothing (handy for connectivity tests).

The endpoint always returns 200 with ``{"ok": ..., "action": ...}``
even when the action itself is a no-op, so external services don't
spam retries on intentional misses.
"""

from __future__ import annotations

import hmac
import secrets

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import Game, IncomingWebhook, _utcnow
from ..words import tr

router = APIRouter(tags=["webhooks"])

VALID_ACTIONS = {"run_grab_sweep", "run_rescan", "monitor_igdb", "noop"}


def _session():
    with SessionLocal() as s:
        yield s


# ---------- CRUD ----------


class WebhookIn(BaseModel):
    name: str
    action: str
    enabled: bool = True


class WebhookOut(BaseModel):
    id: int
    name: str
    action: str
    enabled: bool
    token: str  # only emitted in full-detail views
    call_count: int
    last_called_at: str | None = None


@router.get("/api/webhooks", response_model=list[WebhookOut])
def list_webhooks(s: Session = Depends(_session)) -> list[WebhookOut]:
    rows = s.scalars(select(IncomingWebhook).order_by(IncomingWebhook.id)).all()
    return [
        WebhookOut(
            id=r.id,
            name=r.name,
            action=r.action,
            enabled=r.enabled,
            token=r.token,
            call_count=r.call_count,
            last_called_at=r.last_called_at.isoformat() if r.last_called_at else None,
        )
        for r in rows
    ]


@router.post("/api/webhooks", response_model=WebhookOut, status_code=201)
def create_webhook(
    payload: WebhookIn,
    s: Session = Depends(_session),
) -> WebhookOut:
    if payload.action not in VALID_ACTIONS:
        raise HTTPException(
            status_code=400,
            detail=tr("action must be one of {value}", value=sorted(VALID_ACTIONS)),
        )
    if s.scalar(select(IncomingWebhook).where(IncomingWebhook.name == payload.name)):
        raise HTTPException(
            status_code=409,
            detail=tr("A webhook with that name already exists."),
        )
    row = IncomingWebhook(
        name=payload.name,
        token=secrets.token_urlsafe(32),
        action=payload.action,
        enabled=payload.enabled,
    )
    s.add(row)
    s.commit()
    s.refresh(row)
    return WebhookOut(
        id=row.id,
        name=row.name,
        action=row.action,
        enabled=row.enabled,
        token=row.token,
        call_count=row.call_count,
        last_called_at=None,
    )


@router.delete("/api/webhooks/{webhook_id}", status_code=204)
def delete_webhook(webhook_id: int, s: Session = Depends(_session)) -> None:
    row = s.get(IncomingWebhook, webhook_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    s.delete(row)
    s.commit()


@router.post("/api/webhooks/{webhook_id}/rotate-token", response_model=WebhookOut)
def rotate_token(webhook_id: int, s: Session = Depends(_session)) -> WebhookOut:
    row = s.get(IncomingWebhook, webhook_id)
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Not found"))
    row.token = secrets.token_urlsafe(32)
    s.commit()
    s.refresh(row)
    return WebhookOut(
        id=row.id,
        name=row.name,
        action=row.action,
        enabled=row.enabled,
        token=row.token,
        call_count=row.call_count,
        last_called_at=row.last_called_at.isoformat() if row.last_called_at else None,
    )


# ---------- Receiver ----------


def _action_run_grab_sweep() -> dict:
    from ..services.grab_sweep import run_grab_sweep

    return run_grab_sweep()


def _action_run_rescan() -> dict:
    from ..services.rescan import run_rescan

    return run_rescan()


def _action_monitor_igdb(s: Session, igdb_id: int | None) -> dict:
    if igdb_id is None:
        return {"ok": False, "reason": "missing igdb_id"}
    game = s.scalar(select(Game).where(Game.igdb_id == igdb_id))
    if game is None:
        return {"ok": False, "reason": "no matching game"}
    if not game.monitored:
        game.monitored = True
        s.commit()
    return {"ok": True, "game_id": game.id}


@router.post("/api/webhooks/incoming/{name}")
def receive_webhook(
    name: str,
    payload: dict | None = Body(default=None),
    token_header: str | None = Header(default=None, alias="X-Webhook-Token"),
    token_query: str | None = Query(default=None, alias="token"),
    s: Session = Depends(_session),
) -> dict:
    row = s.scalar(select(IncomingWebhook).where(IncomingWebhook.name == name))
    if row is None:
        raise HTTPException(status_code=404, detail=tr("Webhook not found"))
    if not row.enabled:
        raise HTTPException(status_code=403, detail=tr("Webhook disabled"))

    presented = token_header or token_query or ""
    if not hmac.compare_digest(presented, row.token):
        raise HTTPException(status_code=401, detail=tr("Invalid token"))

    payload = payload or {}
    if row.action == "run_grab_sweep":
        result = _action_run_grab_sweep()
    elif row.action == "run_rescan":
        result = _action_run_rescan()
    elif row.action == "monitor_igdb":
        result = _action_monitor_igdb(s, payload.get("igdb_id"))
    elif row.action == "noop":
        result = {"ok": True}
    else:
        result = {"ok": False, "reason": f"unknown action {row.action!r}"}

    row.call_count += 1
    row.last_called_at = _utcnow()
    s.commit()

    return {"ok": True, "action": row.action, "result": result}
