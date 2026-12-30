"""Named API keys backed by the ``ApiKey`` table.

Plaintext keys are shown once at creation and never stored — the DB
holds a SHA-256 hash and a 8-char prefix for the UI to display.
"""

from __future__ import annotations

import hashlib
import secrets

from sqlalchemy import select

from ..db import SessionLocal
from ..models import ApiKey, _utcnow
from ..words import tr

KEY_BYTES = 20


def _hash(key: str) -> str:
    # An API key, never a password: a stored one is 20 random bytes from
    # secrets.token_hex (create_key), and what a caller sends in X-Api-Key is
    # only looked up by it. A random key can't be guessed, so a fast hash is
    # right; passwords use PBKDF2 (users.py).
    # codeql[py/weak-sensitive-data-hashing]
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def list_keys() -> list[dict]:
    with SessionLocal() as s:
        rows = s.scalars(select(ApiKey).order_by(ApiKey.created_at.desc())).all()
        return [
            {
                "id": r.id,
                "name": r.name,
                "key_prefix": r.key_prefix,
                "revoked": r.revoked,
                "created_at": r.created_at,
                "last_used_at": r.last_used_at,
            }
            for r in rows
        ]


def create_key(name: str) -> dict:
    """Mint a new key. Returns ``{id, name, key, key_prefix}``. The
    ``key`` field is the only chance to capture the plaintext."""
    if not name or len(name) > 64:
        raise ValueError(tr("name must be 1-64 chars"))

    plaintext = secrets.token_hex(KEY_BYTES)
    prefix = plaintext[:8]
    digest = _hash(plaintext)

    with SessionLocal() as s:
        if s.scalar(select(ApiKey).where(ApiKey.name == name)) is not None:
            raise ValueError(tr("A key named {name} already exists", name=repr(name)))
        row = ApiKey(name=name, key_prefix=prefix, key_hash=digest)
        s.add(row)
        s.commit()
        s.refresh(row)
        return {
            "id": row.id,
            "name": row.name,
            "key": plaintext,
            "key_prefix": prefix,
            "created_at": row.created_at,
        }


def revoke(key_id: int) -> bool:
    with SessionLocal() as s:
        row = s.get(ApiKey, key_id)
        if row is None:
            return False
        row.revoked = True
        s.commit()
        return True


def delete(key_id: int) -> bool:
    with SessionLocal() as s:
        row = s.get(ApiKey, key_id)
        if row is None:
            return False
        s.delete(row)
        s.commit()
        return True


def authenticate(presented: str | None) -> str | bool:
    """Returns the key's name (truthy) when ``presented`` matches a
    non-revoked stored key, else False; also stamps ``last_used_at``. Constant-time comparison via
    SHA-256 hash equality (the digest is hex, length-prefixed)."""
    if not presented or len(presented) < 16:
        return False
    digest = _hash(presented)
    with SessionLocal() as s:
        row = s.scalar(select(ApiKey).where(ApiKey.key_hash == digest).where(ApiKey.revoked.is_(False)))
        if row is None:
            return False
        row.last_used_at = _utcnow()
        s.commit()
        return row.name or True
