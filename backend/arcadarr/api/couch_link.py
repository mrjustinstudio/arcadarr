"""Link a TV to RetroCouch with a code, and the web page's RetroCouch tools.

The TV asks for a code (``POST /api/couch/link/start``, no sign-in), shows
it with a QR code for ``/couch/link?code=...``, and polls
(``POST /api/couch/link/poll``) with the secret it got. On the web page
someone signed in to Arcadarr approves the code; the TV's next poll gets
its own key, once. That key works on ``/api/couch/*`` only
(``services/couch_devices.py``).

Who may approve: whoever may use Arcadarr's other admin pages. With
sign-in on, a session or a named API key (never a TV's key); with sign-in
off, anyone who can reach Arcadarr, as with Settings > Security's keys.

The same admin rule covers the page's profile and save tools under
``/api/couch/admin`` and the linked-TV list under ``/api/couch/devices``.

See ``docs/couch-api.md``.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from collections import deque
from datetime import timedelta
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .. import runtime_config, security
from ..db import SessionLocal
from ..models import CouchDevice, CouchLink, CouchProfile, CouchSave, Game, Platform, _utcnow
from ..services import couch_devices
from ..words import tr
from . import couch

# Six characters with nothing that reads two ways (no 0/O, 1/I/L).
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LEN = 6
LINK_TTL = 600  # seconds a code lasts
POLL_INTERVAL = 3  # seconds the TV should wait between polls
# After Approve the TV has at least this long to pick its key up.
PICKUP_GRACE = 120
# Expired and finished links are kept this long, so a late poll still gets
# a clear 410, then deleted.
KEEP_OLD = 3600

MAX_PENDING = 50  # codes waiting at once, from everyone
STARTS_PER_IP = 10  # codes one address may ask for ...
STARTS_WINDOW = 3600  # ... per hour
BAD_POLLS_PER_IP = 20  # unknown link or wrong secret ...
BAD_POLLS_WINDOW = 600  # ... per 10 minutes
MIN_POLL_GAP = 1.0  # seconds between two polls of one link
BAD_CODES_PER_IP = 10  # wrong codes typed on the web page ...
BAD_CODES_WINDOW = 600  # ... per 10 minutes

SERVER_NAME_KEY = "couch.server_name"
DEFAULT_SERVER_NAME = "Arcadarr"


# ---------- in-memory limits ----------


class _Window:
    """At most ``limit`` hits per key in a sliding ``window`` of seconds."""

    def __init__(self, limit: int, window: float, clock=time.monotonic) -> None:
        self.limit = limit
        self.window = window
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._hits.setdefault(key, deque())
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def full(self, key: str) -> int:
        """Seconds until ``key`` may go again; 0 when it may now."""
        now = self._clock()
        with self._lock:
            q = self._prune(key, now)
            if len(q) < self.limit:
                return 0
            return max(1, int(self.window - (now - q[0]) + 0.999))

    def hit(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            self._prune(key, now).append(now)
            if len(self._hits) > 10_000:  # forget quiet clients
                for k in [k for k, q in self._hits.items() if not q]:
                    del self._hits[k]


_starts = _Window(STARTS_PER_IP, STARTS_WINDOW)
_bad_polls = _Window(BAD_POLLS_PER_IP, BAD_POLLS_WINDOW)
_bad_codes = _Window(BAD_CODES_PER_IP, BAD_CODES_WINDOW)
_last_poll: dict[str, float] = {}
_last_poll_lock = Lock()


def reset_limits() -> None:
    """Forget every count (tests)."""
    global _starts, _bad_polls, _bad_codes
    _starts = _Window(STARTS_PER_IP, STARTS_WINDOW)
    _bad_polls = _Window(BAD_POLLS_PER_IP, BAD_POLLS_WINDOW)
    _bad_codes = _Window(BAD_CODES_PER_IP, BAD_CODES_WINDOW)
    with _last_poll_lock:
        _last_poll.clear()


def _too_many(wait: int, detail: str) -> HTTPException:
    return HTTPException(status_code=429, detail=detail, headers={"Retry-After": str(wait)})


# ---------- helpers ----------


def _session():
    with SessionLocal() as s:
        yield s


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _iso(dt) -> str | None:
    return None if dt is None else dt.isoformat() + "Z"


def _client(request: Request) -> str:
    return couch_devices.client_ip(request)


def display_code(code: str) -> str:
    return f"{code[:3]}-{code[3:]}"


def normalize_code(raw: str | None) -> str | None:
    """``"abc-def"``, ``"ABC DEF"`` or ``"abcdef"`` → ``"ABCDEF"``; None if
    it can't be a code."""
    if not raw:
        return None
    code = re.sub(r"[\s-]", "", raw).upper()
    if len(code) != CODE_LEN or any(c not in ALPHABET for c in code):
        return None
    return code


def server_name() -> str:
    raw = runtime_config.get_with_fallback(SERVER_NAME_KEY)
    if isinstance(raw, str) and raw.strip():
        return raw.strip()[:60]
    return DEFAULT_SERVER_NAME


def require_admin(request: Request) -> None:
    """Who may use Arcadarr's admin pages. A TV's key is never enough."""
    if not security.is_auth_required():
        return
    cookie = request.cookies.get(security.SESSION_COOKIE)
    api_key = request.headers.get("x-api-key") or request.query_params.get("api_key")
    if security.authenticate_request(cookie=cookie, api_key=api_key) is None:
        raise HTTPException(
            status_code=401, detail=tr("Authentication required"), headers={"WWW-Authenticate": "X-Api-Key"}
        )


def _purge(s: Session) -> None:
    """Delete old links, and TVs approved but never picked up."""
    now = _utcnow()
    s.execute(delete(CouchLink).where(CouchLink.expires_at < now - timedelta(seconds=KEEP_OLD)))
    stale = select(CouchLink.device_id).where(
        CouchLink.status == "approved", CouchLink.expires_at < now, CouchLink.device_id.is_not(None)
    )
    s.execute(delete(CouchDevice).where(CouchDevice.key_hash.is_(None), CouchDevice.id.in_(stale)))
    orphan_cutoff = now - timedelta(seconds=LINK_TTL + PICKUP_GRACE + KEEP_OLD)
    s.execute(
        delete(CouchDevice).where(CouchDevice.key_hash.is_(None), CouchDevice.created_at < orphan_cutoff)
    )
    s.commit()


def _live(now):
    return (CouchLink.status == "pending", CouchLink.expires_at > now)


# ---------- the TV: start and poll (no sign-in) ----------


class _Name(BaseModel):
    @staticmethod
    def clean(v: str) -> str:
        v = re.sub(r"[\x00-\x1f\x7f]", "", v).strip()
        if not v:
            raise ValueError(tr("name can't be blank"))
        return v


class StartIn(_Name):
    device_name: str = Field(min_length=1, max_length=60)
    platform: str = Field(default="tvos", pattern=r"^[a-z0-9_-]{1,16}$")

    @field_validator("device_name")
    @classmethod
    def _n(cls, v: str) -> str:
        return cls.clean(v)


class PollIn(BaseModel):
    link_id: str = Field(min_length=1, max_length=64)
    poll_secret: str = Field(min_length=1, max_length=128)


link_router = APIRouter(prefix="/api/couch/link", tags=["couch"])


@link_router.post("/start")
def link_start(payload: StartIn, request: Request, s: Session = Depends(_session)) -> dict:
    ip = _client(request)
    wait = _starts.full(ip)
    if wait:
        raise _too_many(wait, tr("Too many link codes from this address. Try again later."))
    _purge(s)
    now = _utcnow()
    pending = s.scalar(select(func.count()).select_from(CouchLink).where(*_live(now))) or 0
    if pending >= MAX_PENDING:
        raise _too_many(60, tr("Too many TVs are waiting to be linked. Try again in a few minutes."))
    for _ in range(20):
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))
        taken = s.scalar(
            select(CouchLink.id).where(
                CouchLink.code == code,
                CouchLink.status.in_(("pending", "approved")),
                CouchLink.expires_at > now,
            )
        )
        if taken is None:
            break
    else:  # pragma: no cover - 887 million codes, at most 50 in use
        raise HTTPException(status_code=503, detail=tr("Couldn't make a code. Try again."))
    secret = secrets.token_urlsafe(32)
    link = CouchLink(
        id=secrets.token_urlsafe(16),
        code=code,
        device_name=payload.device_name,
        platform=payload.platform,
        poll_secret_hash=_sha(secret),
        client_ip=ip[:64],
        status="pending",
        created_at=now,
        expires_at=now + timedelta(seconds=LINK_TTL),
    )
    s.add(link)
    s.commit()
    _starts.hit(ip)
    shown = display_code(code)
    return {
        "link_id": link.id,
        "code": shown,
        "poll_secret": secret,
        "expires_in": LINK_TTL,
        "interval": POLL_INTERVAL,
        "link_path": f"/couch/link?code={shown}",
    }


def _gone(status: str) -> JSONResponse:
    return JSONResponse({"status": status}, status_code=410)


@link_router.post("/poll")
def link_poll(payload: PollIn, request: Request, s: Session = Depends(_session)) -> Response:
    ip = _client(request)
    wait = _bad_polls.full(ip)
    if wait:
        raise _too_many(wait, tr("Too many bad polls from this address. Try again later."))
    link = s.get(CouchLink, payload.link_id)
    if link is None or not hmac.compare_digest(link.poll_secret_hash, _sha(payload.poll_secret)):
        _bad_polls.hit(ip)
        raise HTTPException(status_code=404, detail=tr("Unknown link"))
    mono = time.monotonic()
    with _last_poll_lock:
        last = _last_poll.get(link.id)
        if last is not None and mono - last < MIN_POLL_GAP:
            raise _too_many(int(MIN_POLL_GAP) or 1, tr("Polling too fast"))
        _last_poll[link.id] = mono
        if len(_last_poll) > 1000:
            for k in [k for k, t in _last_poll.items() if mono - t > LINK_TTL]:
                del _last_poll[k]
    now = _utcnow()
    if link.status == "denied":
        return _gone("denied")
    if link.status == "consumed":
        return _gone("expired")
    if link.expires_at <= now:
        if link.status == "approved" and link.device_id is not None:
            dev = s.get(CouchDevice, link.device_id)
            if dev is not None and dev.key_hash is None:
                s.delete(dev)
            s.commit()
        return _gone("expired")
    if link.status == "pending":
        return JSONResponse({"status": "pending"}, status_code=202)
    # Approved: hand the key over, exactly once.
    dev = s.get(CouchDevice, link.device_id) if link.device_id is not None else None
    if dev is None or dev.key_hash is not None:  # unlinked on the web page before pickup
        link.status = "denied"
        s.commit()
        return _gone("denied")
    took = s.execute(
        update(CouchLink)
        .where(CouchLink.id == link.id, CouchLink.status == "approved")
        .values(status="consumed")
    ).rowcount
    if took != 1:  # another poll got there first
        s.rollback()
        return _gone("expired")
    key = couch_devices.new_key()
    dev.key_hash = couch_devices.hash_key(key)
    dev.last_seen_at = now
    dev.last_ip = ip[:64]
    s.commit()
    return JSONResponse(
        {"status": "approved", "api_key": key, "device_id": dev.id, "server_name": server_name()},
        headers={"Cache-Control": "no-store"},
    )


# ---------- the web page: approve, deny, linked TVs ----------


admin_router = APIRouter(prefix="/api/couch", tags=["couch"], dependencies=[Depends(require_admin)])


class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=16)


class ApproveIn(CodeIn, _Name):
    device_name: str | None = Field(default=None, min_length=1, max_length=60)

    @field_validator("device_name")
    @classmethod
    def _n(cls, v: str | None) -> str | None:
        return None if v is None else cls.clean(v)


class DevicePatch(_Name):
    name: str = Field(min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def _n(cls, v: str) -> str:
        return cls.clean(v)


def _device_out(d: CouchDevice) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "platform": d.platform,
        "linked": d.key_hash is not None,  # false: approved, the TV hasn't picked its key up yet
        "created_at": _iso(d.created_at),
        "last_seen_at": _iso(d.last_seen_at),
        "last_ip": d.last_ip,
    }


def _pending_link(request: Request, s: Session, raw: str) -> CouchLink:
    ip = _client(request)
    wait = _bad_codes.full(ip)
    if wait:
        raise _too_many(wait, tr("Too many wrong codes. Try again in a few minutes."))
    code = normalize_code(raw)
    link = None
    if code is not None:
        link = s.scalar(
            select(CouchLink)
            .where(CouchLink.code == code, *_live(_utcnow()))
            .order_by(CouchLink.created_at.desc())
        )
    if link is None:
        _bad_codes.hit(ip)
        raise HTTPException(
            status_code=404, detail=tr("That code isn't waiting. Check the TV for a new one.")
        )
    return link


@admin_router.get("/link/pending")
def link_pending(s: Session = Depends(_session)) -> list[dict]:
    _purge(s)
    now = _utcnow()
    rows = s.scalars(select(CouchLink).where(*_live(now)).order_by(CouchLink.created_at.desc())).all()
    return [
        {
            "code": display_code(r.code),
            "device_name": r.device_name,
            "platform": r.platform,
            "created_at": _iso(r.created_at),
            "expires_at": _iso(r.expires_at),
            "expires_in": max(0, int((r.expires_at - now).total_seconds())),
            "client_ip": r.client_ip,
        }
        for r in rows
    ]


@admin_router.post("/link/approve")
def link_approve(payload: ApproveIn, request: Request, s: Session = Depends(_session)) -> dict:
    link = _pending_link(request, s, payload.code)
    now = _utcnow()
    dev = CouchDevice(name=payload.device_name or link.device_name, platform=link.platform, created_at=now)
    s.add(dev)
    s.flush()
    link.status = "approved"
    link.device_id = dev.id
    link.expires_at = max(link.expires_at, now + timedelta(seconds=PICKUP_GRACE))
    s.commit()
    return {"ok": True, "device": _device_out(dev)}


@admin_router.post("/link/deny")
def link_deny(payload: CodeIn, request: Request, s: Session = Depends(_session)) -> dict:
    link = _pending_link(request, s, payload.code)
    link.status = "denied"
    s.commit()
    return {"ok": True}


@admin_router.get("/devices")
def list_devices(s: Session = Depends(_session)) -> list[dict]:
    _purge(s)
    rows = s.scalars(select(CouchDevice).order_by(CouchDevice.created_at, CouchDevice.id)).all()
    return [_device_out(d) for d in rows]


def _get_device(s: Session, device_id: int) -> CouchDevice:
    d = s.get(CouchDevice, device_id)
    if d is None:
        raise HTTPException(status_code=404, detail=tr("TV not found"))
    return d


@admin_router.patch("/devices/{device_id}")
def rename_device(device_id: int, payload: DevicePatch, s: Session = Depends(_session)) -> dict:
    d = _get_device(s, device_id)
    d.name = payload.name
    s.commit()
    return _device_out(d)


@admin_router.delete("/devices/{device_id}", status_code=204)
def unlink_device(device_id: int, s: Session = Depends(_session)) -> Response:
    """Unlink a TV: its key stops working on the next request."""
    d = _get_device(s, device_id)
    s.execute(update(CouchLink).where(CouchLink.device_id == d.id).values(device_id=None))
    s.delete(d)
    s.commit()
    return Response(status_code=204)


# ---------- the web page: profiles, saves, server name ----------


class SettingsIn(BaseModel):
    server_name: str = Field(min_length=1, max_length=60)

    @field_validator("server_name")
    @classmethod
    def _n(cls, v: str) -> str:
        return _Name.clean(v)


@admin_router.get("/admin/settings")
def get_settings() -> dict:
    return {"server_name": server_name()}


@admin_router.put("/admin/settings")
def put_settings(payload: SettingsIn) -> dict:
    runtime_config.set_value(SERVER_NAME_KEY, payload.server_name)
    return {"server_name": server_name()}


@admin_router.get("/admin/profiles")
def admin_profiles(s: Session = Depends(_session)) -> list[dict]:
    counts = dict(
        s.execute(select(CouchSave.profile_id, func.count(CouchSave.id)).group_by(CouchSave.profile_id)).all()
    )
    out = []
    for p in s.scalars(select(CouchProfile).order_by(CouchProfile.created_at, CouchProfile.id)).all():
        row = couch._profile_out(p)
        row["save_count"] = counts.get(p.id, 0)
        out.append(row)
    return out


@admin_router.post("/admin/profiles", status_code=201)
def admin_create_profile(payload: couch.ProfileIn, s: Session = Depends(_session)) -> dict:
    return couch.create_profile(payload, s)


@admin_router.patch("/admin/profiles/{pid}")
def admin_patch_profile(pid: int, payload: couch.ProfilePatch, s: Session = Depends(_session)) -> dict:
    return couch.patch_profile(pid, payload, s)


@admin_router.delete("/admin/profiles/{pid}", status_code=204)
def admin_delete_profile(pid: int, s: Session = Depends(_session)) -> Response:
    return couch.delete_profile(pid, s)


@admin_router.get("/admin/profiles/{pid}/saves")
def admin_saves(pid: int, s: Session = Depends(_session)) -> list[dict]:
    """Every save of a profile, newest first, with the game's title and
    system. ``screenshot`` points at the admin copy of the picture."""
    couch._get_profile(s, pid)
    rows = s.execute(
        select(CouchSave, Game.title, Platform.slug)
        .join(Game, Game.id == CouchSave.game_id)
        .join(Platform, Platform.id == Game.platform_id)
        .where(CouchSave.profile_id == pid)
        .order_by(CouchSave.updated_at.desc(), CouchSave.id.desc())
    ).all()
    out = []
    for save, title, slug in rows:
        row = couch._save_out(save)
        if save.has_screenshot:
            row["screenshot"] = (
                f"/api/couch/admin/profiles/{pid}/games/{save.game_id}/saves/{save.kind}/{save.slot}/screenshot"
            )
        row.update(game_title=title, system=slug)
        out.append(row)
    return out


@admin_router.get("/admin/profiles/{pid}/games/{gid}/saves/{kind}/{slot}/screenshot")
def admin_save_screenshot(pid: int, gid: int, kind: str, slot: int) -> Response:
    return couch.get_save_screenshot(pid, gid, kind, slot)


@admin_router.delete("/admin/profiles/{pid}/games/{gid}/saves/{kind}/{slot}", status_code=204)
def admin_delete_save(pid: int, gid: int, kind: str, slot: int, s: Session = Depends(_session)) -> Response:
    return couch.delete_save(pid, gid, kind, slot, s)
