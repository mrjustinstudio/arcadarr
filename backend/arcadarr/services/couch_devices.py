"""Keys for TVs linked to RetroCouch with a code.

A device key is good on ``/api/couch/*`` only (the TV's player API), never
on the rest of Arcadarr: ``security.authenticate_request`` doesn't know
these keys, and only the couch API and the auth middleware's couch branch
call ``authenticate`` here. The database holds a SHA-256 of each key;
unlinking a TV deletes its row, so its key stops working at once.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import select

from ..db import SessionLocal
from ..models import CouchDevice, _utcnow

KEY_BYTES = 24  # 48 hex characters
# last_seen_at is written at most this often per TV (a game grid asks for
# dozens of covers at once).
SEEN_EVERY = timedelta(seconds=60)


def hash_key(key: str) -> str:
    # A TV's device key, never a password: 24 random bytes from
    # secrets.token_hex (new_key), and what a TV sends is only looked up by
    # it. A random key can't be guessed, so a fast hash is right.
    # codeql[py/weak-sensitive-data-hashing]
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def new_key() -> str:
    return secrets.token_hex(KEY_BYTES)


def authenticate(presented: str | None, client_ip: str | None = None) -> int | None:
    """The linked TV's id when ``presented`` is its key, else None."""
    if not presented or len(presented) < 16 or len(presented) > 256:
        return None
    digest = hash_key(presented)
    with SessionLocal() as s:
        row = s.scalar(select(CouchDevice).where(CouchDevice.key_hash == digest))
        if row is None:
            return None
        now = _utcnow()
        if row.last_seen_at is None or now - row.last_seen_at >= SEEN_EVERY or row.last_ip != client_ip:
            row.last_seen_at = now
            row.last_ip = (client_ip or "")[:64] or None
            s.commit()
        return row.id


def presented_key(request) -> str | None:
    return request.headers.get("x-api-key") or request.query_params.get("api_key")


def client_ip(request) -> str:
    return request.client.host if request.client else "unknown"


def device_for(request) -> int | None:
    """``authenticate`` for a request, remembered on it so the middleware
    and the route don't look the key up twice."""
    cached = getattr(request.state, "couch_device_id", None)
    if cached is not None:
        return cached
    device_id = authenticate(presented_key(request), client_ip(request))
    if device_id is not None:
        request.state.couch_device_id = device_id
    return device_id
