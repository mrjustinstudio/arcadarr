"""RetroCouch two-player lobbies: a game waiting for a second TV, and the
WebSocket that relays netplay messages between the two.

Lightweight lockstep netplay, LAN only. Both Apple TVs run the same core
and ROM. The host (player 1) makes a lobby by picking a game; a second TV
joins it from the list and becomes player 2. Their WebSockets on
``/api/couch/lobbies/{id}/ws`` are joined back to back: every frame one
side sends is handed to the other unchanged. Arcadarr never runs games and
never reads the netplay messages beyond a JSON check on text frames.

Lobbies live in memory only (no tables). One closes when its host leaves,
when either player leaves once someone has joined, when its host's
WebSocket hasn't connected within ``HOST_CONNECT_GRACE`` seconds, or after
``IDLE_TTL`` seconds without a relayed message.

Auth is the couch API's: a linked TV's key, a named key or a session. On
the WebSocket the key goes in the ``X-Api-Key`` header or in the first
message (``hello``), never in the URL, because the server log records
WebSocket URLs. Each seat also has its own ``seat_token``, handed out once
by create or join, so a TV can only take the seat it was given.

See ``docs/couch-api.md`` ("Two-player lobbies" and "Netplay protocol").
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, WebSocket
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketDisconnect, WebSocketState

from .. import outside_json, security
from ..db import SessionLocal
from ..models import CouchProfile, _utcnow
from ..services import couch_devices
from ..words import tr
from . import couch

logger = logging.getLogger(__name__)

IDLE_TTL = 600.0  # seconds without a relayed message before a lobby closes
HOST_CONNECT_GRACE = 60.0  # seconds the host has to open its WebSocket
HELLO_TIMEOUT = 10.0  # seconds a new WebSocket has to send ``hello``
SWEEP_EVERY = 15.0  # seconds between expiry checks while a socket is quiet
MAX_LOBBIES = 50

MAX_BINARY_BYTES = 65_536 + 256  # a 64 KiB state chunk plus its header
MAX_TEXT_BYTES = 8_192
# Per connection: messages (burst, per second) and bytes (burst, per second).
# 60 inputs a second plus a few state chunks sit far below both.
MSG_BURST, MSG_RATE = 600.0, 300.0
BYTE_BURST, BYTE_RATE = 8 * 1024 * 1024.0, 4 * 1024 * 1024.0

# Text message types only the server sends; a TV may not send them.
SERVER_TYPES = frozenset({"welcome", "peer_joined", "peer_left", "lobby_closed", "pong", "error"})

# WebSocket close codes (4000-4999 are free for applications).
CLOSE_NORMAL = 1000
CLOSE_BAD_HELLO = 4400
CLOSE_AUTH = 4401
CLOSE_NOT_FOUND = 4404
CLOSE_HELLO_TIMEOUT = 4408
CLOSE_SEAT_TAKEN = 4409
CLOSE_LOBBY_CLOSED = 4410
CLOSE_TOO_BIG = 4413
CLOSE_RATE = 4429


# ---------- the in-memory store ----------


class _Bucket:
    def __init__(self, burst: float, rate: float) -> None:
        self.burst = burst
        self.rate = rate
        self.tokens = burst
        self.at = time.monotonic()

    def take(self, n: float) -> bool:
        now = time.monotonic()
        self.tokens = min(self.burst, self.tokens + (now - self.at) * self.rate)
        self.at = now
        if self.tokens < n:
            return False
        self.tokens -= n
        return True


class _Conn:
    """One player's WebSocket, with a lock so two tasks never write to it at
    once (its own relay and the server's events)."""

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.lock = asyncio.Lock()
        self.msgs = _Bucket(MSG_BURST, MSG_RATE)
        self.bytes = _Bucket(BYTE_BURST, BYTE_RATE)

    async def send_text(self, text: str) -> None:
        async with self.lock:
            await self.ws.send_text(text)

    async def send_bytes(self, data: bytes) -> None:
        async with self.lock:
            await self.ws.send_bytes(data)

    async def send_event(self, payload: dict) -> None:
        with contextlib.suppress(Exception):
            await self.send_text(json.dumps(payload))

    async def close(self, code: int) -> None:
        with contextlib.suppress(Exception):
            if self.ws.application_state == WebSocketState.CONNECTED:
                await self.ws.close(code=code)


@dataclass
class Seat:
    profile_id: int
    name: str
    color: str
    avatar: str
    token: str
    conn: _Conn | None = None


@dataclass
class Lobby:
    id: str
    game: dict
    host: Seat
    created_at: datetime
    born: float
    last_activity: float
    guest: Seat | None = None
    status: str = "waiting"  # waiting -> full -> closed
    close_reason: str | None = None
    host_connected_once: bool = False

    def seat(self, role: str) -> Seat | None:
        return self.host if role == "p1" else self.guest

    def other(self, role: str) -> Seat | None:
        return self.guest if role == "p1" else self.host


def _iso(dt: datetime) -> str:
    return dt.isoformat() + "Z"


def _player(seat: Seat | None) -> dict | None:
    if seat is None:
        return None
    return {"profile_id": seat.profile_id, "name": seat.name, "color": seat.color, "avatar": seat.avatar}


def lobby_out(lobby: Lobby) -> dict:
    return {
        "id": lobby.id,
        "status": lobby.status,
        "game": lobby.game,
        "host": _player(lobby.host),
        "guest": _player(lobby.guest),
        "created_at": _iso(lobby.created_at),
    }


class LobbyStore:
    """Every lobby, guarded by one asyncio lock. Expiry is checked whenever
    the store is used and while sockets sit quiet, so nothing runs in the
    background."""

    def __init__(self) -> None:
        self.lobbies: dict[str, Lobby] = {}
        self._lock: asyncio.Lock | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def lock(self) -> asyncio.Lock:
        # One lock per event loop (the server has one; each test app its own).
        loop = asyncio.get_running_loop()
        if self._lock is None or self._loop is not loop:
            self._lock = asyncio.Lock()
            self._loop = loop
        return self._lock

    def reset(self) -> None:
        self.lobbies.clear()
        self._lock = None
        self._loop = None

    def _expired(self, lobby: Lobby, now: float) -> str | None:
        if now - lobby.last_activity >= IDLE_TTL:
            return "expired"
        if not lobby.host_connected_once and now - lobby.born >= HOST_CONNECT_GRACE:
            return "host_never_connected"
        return None

    def sweep_locked(self) -> list[tuple[Lobby, str]]:
        """Take expired lobbies out (caller holds the lock). Returns them so
        the caller can tell their sockets, outside the lock."""
        now = time.monotonic()
        gone = []
        for lobby in list(self.lobbies.values()):
            reason = self._expired(lobby, now)
            if reason is not None:
                gone.append((lobby, reason))
                self._close_locked(lobby, reason)
        return gone

    def _close_locked(self, lobby: Lobby, reason: str) -> None:
        lobby.status = "closed"
        lobby.close_reason = reason
        self.lobbies.pop(lobby.id, None)


STORE = LobbyStore()


def reset() -> None:
    """Forget every lobby (tests)."""
    STORE.reset()


async def _notify_closed(lobby: Lobby, reason: str, skip: _Conn | None = None) -> None:
    for seat in (lobby.host, lobby.guest):
        if seat is None or seat.conn is None or seat.conn is skip:
            continue
        await seat.conn.send_event({"type": "lobby_closed", "reason": reason})
        await seat.conn.close(CLOSE_NORMAL)


async def _sweep() -> None:
    async with STORE.lock():
        gone = STORE.sweep_locked()
    for lobby, reason in gone:
        await _notify_closed(lobby, reason)


# ---------- REST ----------


router = APIRouter(prefix="/api/couch/lobbies", tags=["couch"], dependencies=[Depends(couch.require_auth)])


class CreateIn(BaseModel):
    game_id: int
    profile_id: int


class JoinIn(BaseModel):
    profile_id: int


class LeaveIn(BaseModel):
    seat_token: str = Field(min_length=16, max_length=128)


def _game_and_profile(game_id: int | None, profile_id: int) -> tuple[dict | None, Seat]:
    """The game as lobbies show it (with the exact ROM's SHA-1, so both TVs
    can check they hold the same file) and the player's seat."""
    with SessionLocal() as s:
        game = None
        if game_id is not None:
            g, p, ed = couch._couch_game(s, game_id)
            info, _ = couch._rom_info(s, ed, p)
            game = {
                "id": g.id,
                "title": g.title,
                "system": p.slug,
                "system_name": p.short_name or p.name,
                "cover": couch._cover(g),
                "file": {"name": info.name, "size": info.size, "sha1": info.sha1},
            }
        prof = s.get(CouchProfile, profile_id)
        if prof is None:
            raise HTTPException(status_code=404, detail=tr("Profile not found"))
        seat = Seat(
            profile_id=prof.id,
            name=prof.name,
            color=prof.color,
            avatar=prof.avatar or "",
            token=secrets.token_urlsafe(24),
        )
        return game, seat


def _new_id() -> str:
    while True:
        lid = secrets.token_urlsafe(6)
        if lid not in STORE.lobbies:
            return lid


@router.get("")
async def list_lobbies() -> list[dict]:
    """Lobbies waiting for a second player, oldest first."""
    await _sweep()
    async with STORE.lock():
        rows = [lobby_out(lb) for lb in STORE.lobbies.values() if lb.status == "waiting"]
    return rows


@router.post("", status_code=201)
async def create_lobby(payload: CreateIn) -> dict:
    game, seat = await run_in_threadpool(_game_and_profile, payload.game_id, payload.profile_id)
    await _sweep()
    now = time.monotonic()
    async with STORE.lock():
        if len(STORE.lobbies) >= MAX_LOBBIES:
            raise HTTPException(status_code=429, detail=tr("Too many lobbies open"))
        lobby = Lobby(id=_new_id(), game=game, host=seat, created_at=_utcnow(), born=now, last_activity=now)
        STORE.lobbies[lobby.id] = lobby
        out = lobby_out(lobby)
    return {"lobby_id": lobby.id, "role": "p1", "seat_token": seat.token, "lobby": out}


@router.get("/{lobby_id}")
async def get_lobby(lobby_id: str) -> dict:
    await _sweep()
    async with STORE.lock():
        lobby = STORE.lobbies.get(lobby_id)
        if lobby is None:
            raise HTTPException(status_code=404, detail=tr("Lobby not found"))
        return lobby_out(lobby)


@router.post("/{lobby_id}/join")
async def join_lobby(lobby_id: str, payload: JoinIn) -> dict:
    _, seat = await run_in_threadpool(_game_and_profile, None, payload.profile_id)
    await _sweep()
    async with STORE.lock():
        lobby = STORE.lobbies.get(lobby_id)
        if lobby is None:
            raise HTTPException(status_code=404, detail=tr("Lobby not found"))
        if lobby.status != "waiting" or lobby.guest is not None:
            raise HTTPException(status_code=409, detail=tr("Someone already joined this lobby"))
        lobby.guest = seat
        lobby.status = "full"
        lobby.last_activity = time.monotonic()
        out = lobby_out(lobby)
    return {"lobby_id": lobby.id, "role": "p2", "seat_token": seat.token, "lobby": out}


def _role_for(lobby: Lobby, token: str) -> str | None:
    if hmac.compare_digest(lobby.host.token, token):
        return "p1"
    if lobby.guest is not None and hmac.compare_digest(lobby.guest.token, token):
        return "p2"
    return None


@router.post("/{lobby_id}/leave", status_code=204)
async def leave_lobby(lobby_id: str, payload: LeaveIn) -> None:
    """Either player leaving closes the lobby; the other one is told."""
    async with STORE.lock():
        lobby = STORE.lobbies.get(lobby_id)
        if lobby is None:
            return None  # already gone: leaving twice is fine
        role = _role_for(lobby, payload.seat_token)
        if role is None:
            raise HTTPException(status_code=403, detail=tr("That seat token isn't for this lobby"))
        STORE._close_locked(lobby, "host_left" if role == "p1" else "guest_left")
    other = lobby.other(role)
    if other is not None and other.conn is not None:
        await other.conn.send_event({"type": "peer_left", "role": role, "reason": "left"})
    await _notify_closed(lobby, lobby.close_reason or "closed")
    return None


# ---------- WebSocket ----------


ws_router = APIRouter(tags=["couch"])


def _key_ok(key: str | None, cookie: str | None, ip: str) -> bool:
    if security.authenticate_request(cookie=cookie, api_key=key) is not None:
        return True
    return couch_devices.authenticate(key, ip) is not None


async def _authed(ws: WebSocket, hello_key: str | None) -> bool:
    cookie = ws.cookies.get(security.SESSION_COOKIE)
    ip = ws.client.host if ws.client else "unknown"
    for key in (ws.headers.get("x-api-key"), hello_key):
        if (key or cookie) and await run_in_threadpool(_key_ok, key, cookie, ip):
            return True
    return False


async def _refuse(ws: WebSocket, code: int, message: str) -> None:
    with contextlib.suppress(Exception):
        await ws.send_text(json.dumps({"type": "error", "code": code, "message": message}))
        await ws.close(code=code)


async def _read_hello(ws: WebSocket) -> dict | None:
    try:
        msg = await asyncio.wait_for(ws.receive(), timeout=HELLO_TIMEOUT)
    except TimeoutError:
        await _refuse(ws, CLOSE_HELLO_TIMEOUT, "Send hello first")
        return None
    if msg["type"] == "websocket.disconnect":
        return None
    text = msg.get("text")
    try:
        hello = outside_json.loads(text) if text and len(text) <= MAX_TEXT_BYTES else None
    except ValueError:
        hello = None
    if (
        not isinstance(hello, dict)
        or hello.get("type") != "hello"
        or not isinstance(hello.get("seat_token"), str)
    ):
        await _refuse(ws, CLOSE_BAD_HELLO, "The first message must be hello with a seat_token")
        return None
    return hello


async def _seat_down(ws: WebSocket, lobby_id: str, token: str) -> tuple[Lobby, str, _Conn] | None:
    await _sweep()
    async with STORE.lock():
        lobby = STORE.lobbies.get(lobby_id)
        if lobby is None:
            code, why = CLOSE_NOT_FOUND, "Lobby not found or closed"
        else:
            role = _role_for(lobby, token)
            seat = lobby.seat(role) if role else None
            if seat is None:
                code, why = CLOSE_NOT_FOUND, "That seat token isn't for this lobby"
            elif seat.conn is not None:
                code, why = CLOSE_SEAT_TAKEN, "This seat is already connected"
            else:
                conn = _Conn(ws)
                seat.conn = conn
                if role == "p1":
                    lobby.host_connected_once = True
                lobby.last_activity = time.monotonic()
                other = lobby.other(role)
                welcome = {
                    "type": "welcome",
                    "role": role,
                    "lobby": lobby_out(lobby),
                    "peer_connected": other is not None and other.conn is not None,
                    "limits": {"max_binary": MAX_BINARY_BYTES, "max_text": MAX_TEXT_BYTES},
                }
                peer = other.conn if other is not None else None
                code = 0
    if code:
        await _refuse(ws, code, why)
        return None
    await conn.send_event(welcome)
    if peer is not None:
        await peer.send_event({"type": "peer_joined", "role": role, "player": _player(seat)})
        other_role = "p2" if role == "p1" else "p1"
        await conn.send_event({"type": "peer_joined", "role": other_role, "player": _player(other)})
    return lobby, role, conn


async def _relay(lobby: Lobby, role: str, conn: _Conn) -> str:
    """Hand each message to the other player until this socket goes. Returns
    why it stopped."""
    ws = conn.ws
    while True:
        if lobby.status == "closed":
            return "closed"
        msg = await ws.receive()
        if msg["type"] == "websocket.disconnect":
            return "disconnected"
        data = msg.get("bytes")
        text = msg.get("text")
        size = len(data) if data is not None else len((text or "").encode("utf-8"))
        limit = MAX_BINARY_BYTES if data is not None else MAX_TEXT_BYTES
        if size > limit:
            await _refuse(ws, CLOSE_TOO_BIG, f"Messages are limited to {limit} bytes")
            return "too_big"
        if not conn.msgs.take(1) or not conn.bytes.take(size):
            await _refuse(ws, CLOSE_RATE, "Too many messages")
            return "rate"
        if text is not None:
            try:
                parsed = outside_json.loads(text)
            except ValueError:
                parsed = None
            if not isinstance(parsed, dict) or not isinstance(parsed.get("type"), str):
                why = "Text must be a JSON object with a type"
                await conn.send_event({"type": "error", "code": "bad_message", "message": why})
                continue
            if parsed["type"] == "ping":
                await conn.send_event({"type": "pong", "t": parsed.get("t")})
                continue
            if parsed["type"] in SERVER_TYPES or parsed["type"] == "hello":
                await conn.send_event({"type": "error", "code": "reserved", "message": "Reserved type"})
                continue
        lobby.last_activity = time.monotonic()
        other = lobby.other(role)
        peer = other.conn if other is not None else None
        if peer is None:
            continue  # nobody to hand it to yet: dropped (see the docs)
        try:
            if data is not None:
                await peer.send_bytes(data)
            else:
                await peer.send_text(text)
        except Exception:
            pass  # the peer's own loop notices it went


async def _watchdog(lobby: Lobby) -> None:
    """While a socket is open, close lobbies that went idle (this one
    included: closing it ends the socket's read)."""
    while lobby.status != "closed":
        await asyncio.sleep(SWEEP_EVERY)
        await _sweep()


async def _seat_up(lobby: Lobby, role: str, conn: _Conn, why: str) -> None:
    """This player is gone: the lobby closes and the other one is told."""
    async with STORE.lock():
        seat = lobby.seat(role)
        if seat is not None and seat.conn is conn:
            seat.conn = None
        already = lobby.status == "closed"
        if not already:
            STORE._close_locked(lobby, "host_left" if role == "p1" else "guest_left")
    if already:
        return
    other = lobby.other(role)
    if other is not None and other.conn is not None:
        await other.conn.send_event({"type": "peer_left", "role": role, "reason": why})
    await _notify_closed(lobby, lobby.close_reason or "closed", skip=conn)


@ws_router.websocket("/api/couch/lobbies/{lobby_id}/ws")
async def lobby_socket(ws: WebSocket, lobby_id: str) -> None:
    await ws.accept()
    hello = await _read_hello(ws)
    if hello is None:
        return
    key = hello.get("api_key")
    if not await _authed(ws, key if isinstance(key, str) else None):
        await _refuse(ws, CLOSE_AUTH, "Authentication required")
        return
    seated = await _seat_down(ws, lobby_id, hello["seat_token"])
    if seated is None:
        return
    lobby, role, conn = seated
    watch = asyncio.create_task(_watchdog(lobby))
    why = "disconnected"
    try:
        why = await _relay(lobby, role, conn)
    except (WebSocketDisconnect, RuntimeError):
        # RuntimeError: the socket was closed from the other side's task
        # (the lobby closed) while this one was reading.
        why = "disconnected"
    except Exception:
        logger.exception("Lobby socket failed")
        why = "error"
    finally:
        watch.cancel()
        # Shielded: if this handler is being cancelled (server shutting
        # down, or a test client leaving), the lobby still closes and the
        # other player is still told.
        await asyncio.shield(_seat_up(lobby, role, conn, why))
        await conn.close(CLOSE_NORMAL)
