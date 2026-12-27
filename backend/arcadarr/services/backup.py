"""SQLite online backup + auto-rotation + optional encryption + webhook.

Pipeline:

1. ``sqlite3.Connection.backup`` writes the live DB to a temp file.
2. The temp file is gzipped + (optionally) AES-256-GCM encrypted with
   a key derived from a passphrase via PBKDF2-SHA256 (200k iters,
   16-byte salt). Encrypted backups have a ``.db.gz.enc`` suffix and
   are restored with ``arcadarr decrypt-backup`` (cli.py).
3. Old backups beyond ``KEEP`` are unlinked.
4. If ``security.backup_webhook_url`` is set, the resulting file is
   POSTed to the webhook as multipart so the operator can ship it
   off-host (Backblaze, S3, etc.).

Settings keys (read via ``runtime_config``):

- ``security.backup_passphrase`` — empty disables encryption.
- ``security.backup_webhook_url`` — empty disables the webhook.
- ``security.backup_webhook_auth_header`` — optional Authorization
  header value (e.g. ``Bearer abc``) for the webhook.
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import os
import secrets
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from .. import runtime_config
from ..config import settings

KEEP = 7
PBKDF2_ITERS = 200_000
PBKDF2_SALT_BYTES = 16
NONCE_BYTES = 12

PASSPHRASE_KEY = "security.backup_passphrase"
WEBHOOK_URL_KEY = "security.backup_webhook_url"
WEBHOOK_AUTH_KEY = "security.backup_webhook_auth_header"


def _backups_dir() -> Path:
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    return settings.backups_dir


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _next_backup_name(*, encrypted: bool) -> str:
    base = f"arcadarr-{_stamp()}"
    return f"{base}.db.gz.enc" if encrypted else f"{base}.db.gz"


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, PBKDF2_ITERS)


def _encrypt_blob(plaintext: bytes, passphrase: str) -> bytes:
    """Build ``salt(16) || nonce(12) || ciphertext+tag``. AES-256-GCM."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = secrets.token_bytes(PBKDF2_SALT_BYTES)
    nonce = secrets.token_bytes(NONCE_BYTES)
    key = _derive_key(passphrase, salt)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, associated_data=None)
    return salt + nonce + ciphertext


def decrypt_blob(blob: bytes, passphrase: str) -> bytes:
    """Counterpart to ``_encrypt_blob`` — used by the recovery script."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = blob[:PBKDF2_SALT_BYTES]
    nonce = blob[PBKDF2_SALT_BYTES : PBKDF2_SALT_BYTES + NONCE_BYTES]
    rest = blob[PBKDF2_SALT_BYTES + NONCE_BYTES :]
    key = _derive_key(passphrase, salt)
    return AESGCM(key).decrypt(nonce, rest, associated_data=None)


def _post_to_webhook(target: Path) -> bool:
    url = runtime_config.get_with_fallback(WEBHOOK_URL_KEY)
    if not url:
        return False
    auth = runtime_config.get_with_fallback(WEBHOOK_AUTH_KEY)
    headers: dict[str, str] = {}
    if auth:
        headers["Authorization"] = str(auth)
    try:
        with httpx.Client(timeout=60.0) as h:
            with target.open("rb") as fh:
                res = h.post(
                    str(url),
                    files={"backup": (target.name, fh, "application/octet-stream")},
                    headers=headers,
                )
                res.raise_for_status()
        return True
    except (httpx.HTTPError, OSError):
        return False


def run_backup() -> dict:
    """Take one backup, encrypt + ship if configured, prune old ones.

    Returns ``{path, size_bytes, encrypted, webhook_ok, kept}``.
    """
    # Backups are SQLite-only. With Postgres / external databases the
    # operator is expected to use their dump tooling (pg_dump, etc.).
    # We skip cleanly rather than dying noisily.
    if settings.database_url and not settings.database_url.startswith("sqlite"):
        return {
            "path": None,
            "size_bytes": 0,
            "encrypted": False,
            "webhook_ok": False,
            "kept": 0,
            "skipped": True,
            "skip_reason": "external database",
        }
    src_path = settings.db_path
    if not src_path.exists():
        return {
            "path": None,
            "size_bytes": 0,
            "encrypted": False,
            "webhook_ok": False,
            "kept": 0,
            "skipped": True,
        }

    # Materialise the SQLite snapshot to a tmp file first.
    tmp = _backups_dir() / f".tmp-{_stamp()}-{os.getpid()}.db"
    src = sqlite3.connect(str(src_path))
    dst = sqlite3.connect(str(tmp))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    raw = tmp.read_bytes()
    tmp.unlink(missing_ok=True)

    passphrase = runtime_config.get_with_fallback(PASSPHRASE_KEY)
    encrypted = bool(passphrase)

    compressed = gzip.compress(raw, compresslevel=6)
    if encrypted:
        body = _encrypt_blob(compressed, str(passphrase))
    else:
        body = compressed

    target = _backups_dir() / _next_backup_name(encrypted=encrypted)
    target.write_bytes(body)
    size = target.stat().st_size

    backups = sorted(_backups_dir().glob("arcadarr-*.db*"), reverse=True)
    for old in backups[KEEP:]:
        try:
            old.unlink()
        except OSError:
            pass

    webhook_ok = _post_to_webhook(target)

    return {
        "path": str(target),
        "size_bytes": size,
        "encrypted": encrypted,
        "webhook_ok": webhook_ok,
        "kept": min(len(backups), KEEP),
    }


def list_backups() -> list[dict]:
    if not settings.backups_dir.exists():
        return []
    rows = []
    for path in sorted(settings.backups_dir.glob("arcadarr-*.db*"), reverse=True):
        stat = path.stat()
        rows.append(
            {
                "name": path.name,
                "path": str(path),
                "size_bytes": stat.st_size,
                "mtime": stat.st_mtime,
                "encrypted": path.suffix == ".enc",
            }
        )
    return rows


async def backup_loop() -> None:
    from . import intervals, loop_status

    while True:
        try:
            if intervals.is_enabled("backup"):
                started = time.time()
                summary = await asyncio.to_thread(run_backup)
                loop_status.record_run(
                    "backup",
                    started_at=started,
                    ok=True,
                    message=(
                        f"backed up {'(encrypted) ' if summary.get('encrypted') else ''}"
                        f"to {summary.get('path') or '(no db)'}"
                    ),
                    detail=summary,
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            loop_status.record_run("backup", ok=False, message=str(e))

        delay = intervals.get_interval("backup")
        loop_status.schedule_next("backup", time.time() + delay)
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
