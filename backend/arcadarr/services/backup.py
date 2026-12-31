"""SQLite online backup + auto-rotation + optional encryption + webhook.

Pipeline:

1. ``sqlite3.Connection.backup`` writes the live DB to a temp file.
2. The temp file is gzipped + (optionally) AES-256-GCM encrypted with
   a key derived from a passphrase via PBKDF2-SHA256 (200k iters,
   16-byte salt). Encrypted backups have a ``.db.gz.enc`` suffix and
   are decrypted with ``arcadarr decrypt-backup`` (cli.py).
3. Old backups beyond ``KEEP`` are unlinked.
4. If ``security.backup_webhook_url`` is set, the resulting file is
   POSTed to the webhook as multipart so the operator can ship it
   off-host (Backblaze, S3, etc.).

Settings keys (read via ``runtime_config``):

- ``security.backup_passphrase`` — empty disables encryption.
- ``security.backup_webhook_url`` — empty disables the webhook.
- ``security.backup_webhook_auth_header`` — optional Authorization
  header value (e.g. ``Bearer abc``) for the webhook.

Restore (``restore_bytes``): the UI (System > Backups), the API and
``arcadarr restore`` all take a listed backup or an uploaded file (plain
``.db.gz``, encrypted ``.db.gz.enc`` or a bare ``.db``), check it is an
Arcadarr database, take a fresh backup of the current one, then copy the
backup into the live database with SQLite's backup API and bring its
schema up to date. A backup holds every setting, API keys and passwords
included, so it must be kept private.
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import os
import re
import secrets
import sqlite3
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from .. import __version__, runtime_config
from ..config import settings
from ..words import tr
from . import reach
from .lifecycle import busy_work

KEEP = 7
# Backups taken before an upgrade are kept apart from the regular ones, so
# a week of daily backups never pushes out the copy from before an upgrade.
KEEP_BEFORE_UPGRADE = 3
PBKDF2_ITERS = 200_000
PBKDF2_SALT_BYTES = 16
NONCE_BYTES = 12

PASSPHRASE_KEY = "security.backup_passphrase"
WEBHOOK_URL_KEY = "security.backup_webhook_url"
WEBHOOK_AUTH_KEY = "security.backup_webhook_auth_header"


def _backups_dir() -> Path:
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    return settings.backups_dir


def _stamp(when: datetime | None = None) -> str:
    return (when or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")


def _clean_version(version: str) -> str:
    return re.sub(r"[^0-9A-Za-z.+-]", "", version)


def _next_backup_name(*, encrypted: bool, before_upgrade_from: str | None = None) -> str:
    """A name no backup has yet. Two backups in one second (a restore's
    safety backup right after "Back up now") get the next free second, so
    one never overwrites the other.

    A backup before an upgrade is named for the version that made the
    database and the one about to change it:
    ``arcadarr-<when>-v0.11.0-before-0.12.0.db.gz`` (no ``-v...`` part when
    the old version isn't known)."""
    from datetime import timedelta

    current = _clean_version(__version__) or "unknown"
    if before_upgrade_from is None:
        middle = f"-v{current}"
    else:
        old = _clean_version(before_upgrade_from)
        middle = (f"-v{old}" if old else "") + f"-before-{current}"
    when = datetime.now(UTC)
    while True:
        base = f"arcadarr-{_stamp(when)}{middle}"
        names = (f"{base}.db.gz.enc", f"{base}.db.gz")
        if not any((settings.backups_dir / n).exists() for n in names):
            return names[0] if encrypted else names[1]
        when += timedelta(seconds=1)


# arcadarr-20261227T190000Z-v0.11.0.db.gz(.enc); names from before the
# version was added have none. Before an upgrade:
# arcadarr-20261229T190000Z-v0.11.0-before-0.12.0.db.gz.
NAME_RE = re.compile(
    r"^arcadarr-(\d{8}T\d{6}Z)(?:-v([0-9A-Za-z.+-]+?))?(?:-before-([0-9A-Za-z.+-]+))?"
    r"\.db\.gz(\.enc)?$"
)


class RestoreError(ValueError):
    """A backup that can't be restored: wrong passphrase, not an Arcadarr
    database, or an install without SQLite. The message is for the user."""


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
    except (*reach.SEND_ERRORS, OSError):
        return False


@busy_work("backup")
def run_backup(before_upgrade_from: str | None = None) -> dict:
    """Take one backup, encrypt + ship if configured, prune old ones.

    ``before_upgrade_from`` marks the backup ``db.init_db`` takes before an
    upgrade: the version that made the database ("" when not known). Those
    are kept apart (``KEEP_BEFORE_UPGRADE``) and not sent to the webhook,
    so a slow webhook never holds up a start.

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

    target = _backups_dir() / _next_backup_name(encrypted=encrypted, before_upgrade_from=before_upgrade_from)
    target.write_bytes(body)
    size = target.stat().st_size

    upgrade = before_upgrade_from is not None
    backups = sorted(
        (p for p in _backups_dir().glob("arcadarr-*.db*") if _is_before_upgrade(p) == upgrade),
        key=_age_key,
        reverse=True,
    )
    for old in backups[KEEP_BEFORE_UPGRADE if upgrade else KEEP :]:
        try:
            old.unlink()
        except OSError:
            pass

    webhook_ok = False if upgrade else _post_to_webhook(target)

    return {
        "path": str(target),
        "size_bytes": size,
        "encrypted": encrypted,
        "webhook_ok": webhook_ok,
        "kept": min(len(backups), KEEP_BEFORE_UPGRADE if upgrade else KEEP),
    }


def find_before_upgrade(old: str, new: str) -> str | None:
    """The newest backup taken before upgrading from ``old`` ("" when not
    known) to ``new``, or None."""
    want_old = _clean_version(old) or None
    want_new = _clean_version(new)
    for row in list_backups():
        if row["before_upgrade_to"] == want_new and row["version"] == want_old:
            return row["name"]
    return None


def _age_key(path: Path) -> tuple[str, int]:
    """Newest last: the time in the name, then the file's own time (two
    backups in one second, or names whose versions sort the wrong way)."""
    m = NAME_RE.match(path.name)
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        mtime = 0
    return (m.group(1) if m else "", mtime)


def _is_before_upgrade(path: Path) -> bool:
    m = NAME_RE.match(path.name)
    return bool(m and m.group(3))


def describe(path: Path) -> dict | None:
    """One backup file as the API lists it, or None for a stray file."""
    m = NAME_RE.match(path.name)
    if not m or not path.is_file():
        return None
    stat = path.stat()
    created = datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    return {
        "name": path.name,
        "path": str(path),
        "size_bytes": stat.st_size,
        "mtime": stat.st_mtime,
        "created_at": created.isoformat(),
        "version": m.group(2),
        # The version about to upgrade the database, for a backup taken
        # before an upgrade; None for the others.
        "before_upgrade_to": m.group(3),
        "encrypted": bool(m.group(4)),
    }


def list_backups() -> list[dict]:
    if not settings.backups_dir.exists():
        return []
    rows = [describe(p) for p in settings.backups_dir.glob("arcadarr-*.db*")]
    return sorted((r for r in rows if r), key=lambda r: r["created_at"], reverse=True)


def find(name: str) -> Path | None:
    """A listed backup by file name. Only names that look like backups, so a
    name can't reach outside the backups folder."""
    if not NAME_RE.match(name or ""):
        return None
    path = settings.backups_dir / name
    return path if path.is_file() else None


def delete(name: str) -> bool:
    path = find(name)
    if path is None:
        return False
    path.unlink()
    return True


def external_database() -> bool:
    return bool(settings.database_url) and not str(settings.database_url).startswith("sqlite")


_SQLITE_MAGIC = b"SQLite format 3\x00"
_GZIP_MAGIC = b"\x1f\x8b"


def decode(blob: bytes, passphrase: str | None = None) -> bytes:
    """A backup's bytes as a plain SQLite database. Takes a ``.db.gz``, an
    encrypted ``.db.gz.enc`` or a bare ``.db``; an encrypted one uses the
    passphrase given, else the one in Settings > Security."""
    if blob.startswith(_SQLITE_MAGIC):
        return blob
    if not blob.startswith(_GZIP_MAGIC):
        phrase = passphrase or runtime_config.get_with_fallback(PASSPHRASE_KEY)
        if not phrase:
            raise RestoreError(tr("This backup is encrypted. Enter its passphrase."))
        try:
            blob = decrypt_blob(blob, str(phrase))
        except Exception as exc:
            raise RestoreError(tr("Wrong passphrase, or not an Arcadarr backup.")) from exc
    try:
        raw = gzip.decompress(blob)
    except (OSError, EOFError) as exc:
        raise RestoreError(tr("Not an Arcadarr backup (it isn't a compressed database).")) from exc
    if not raw.startswith(_SQLITE_MAGIC):
        raise RestoreError(tr("Not an Arcadarr backup (it isn't a database)."))
    return raw


def _check_database(path: Path) -> None:
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            ok = con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            version = 0
            if "schema_migrations" in tables:
                version = con.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] or 0
        finally:
            con.close()
    except sqlite3.Error as exc:
        raise RestoreError(tr("Not an Arcadarr backup (the database can't be read).")) from exc
    if not {"game", "platform", "setting"} <= tables:
        raise RestoreError(tr("Not an Arcadarr backup (it's a different app's database)."))
    if not ok:
        raise RestoreError(tr("The backup's database is damaged."))
    from .. import migrations

    try:
        migrations.check_not_newer(version)
    except migrations.NewerSchemaError as exc:
        raise RestoreError(
            tr(
                "This backup was made by a newer Arcadarr (schema {version}). Upgrade Arcadarr first.",
                version=version,
            )
        ) from exc


def restore_bytes(blob: bytes, passphrase: str | None = None) -> dict:
    """Replace the live database with a backup. Takes a fresh backup of the
    current database first, and returns its name so the user can go back."""
    if external_database():
        raise RestoreError(
            tr(
                "Restore works with the built-in SQLite database only. "
                "Use your database's own tools (pg_dump / pg_restore)."
            )
        )
    raw = decode(blob, passphrase)
    fd, tmp_name = tempfile.mkstemp(suffix=".db", dir=_backups_dir())
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        _check_database(tmp)

        safety = run_backup()
        safety_name = Path(safety["path"]).name if safety.get("path") else None

        from .. import db, migrations

        db.reset_engine()
        settings.db_path.parent.mkdir(parents=True, exist_ok=True)
        # A plain copy of the live database, to put back if the restored
        # one can't be brought up to date (its upgrade backup or a
        # migration fails); the running app then keeps what it had.
        keep = tmp.with_suffix(".before-restore.db")
        if settings.db_path.exists():
            _sqlite_copy(settings.db_path, keep)
        try:
            _sqlite_copy(tmp, settings.db_path)
            db.reset_engine()
            try:
                db.init_db()
            except migrations.StartupProblem as exc:
                db.reset_engine()
                if keep.exists():
                    _sqlite_copy(keep, settings.db_path)
                db.reset_engine()
                raise RestoreError(
                    tr(
                        "Not restored: the backup is from an older Arcadarr and {problem}. "
                        "{detail} The database is as it was.",
                        problem=exc.title[0].lower() + exc.title[1:],
                        detail=exc.public_detail(),
                    )
                ) from exc
            from .. import security

            security.turn_sign_in_back_on_once()  # an older backup may hold 0.11.0's "off"
        finally:
            keep.unlink(missing_ok=True)
    finally:
        tmp.unlink(missing_ok=True)
    return {"restored": True, "safety_backup": safety_name}


def _sqlite_copy(src_path: Path, dst_path: Path) -> None:
    src = sqlite3.connect(str(src_path))
    dst = sqlite3.connect(str(dst_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


NO_BACKUP_ON_POSTGRES = "no backup made: Postgres is backed up with its own tools (pg_dump)"


def summary_words(summary: dict) -> str:
    """The Schedules line for a backup run. A skipped run says no backup was
    made, never "saved 0 bytes" or "backed up to (no db)"."""
    if summary.get("skipped"):
        if summary.get("skip_reason") == "external database":
            return NO_BACKUP_ON_POSTGRES
        return "no backup made: there's no database yet"
    return f"backed up {'(encrypted) ' if summary.get('encrypted') else ''}to {summary.get('path')}"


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
                    message=summary_words(summary),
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
