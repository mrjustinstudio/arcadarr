"""People who sign in, and what each role may do (DESIGN-RULES A8).

The same Admin/User model as Bindarr's ``users.py``:

- **admin** can do everything.
- **user** browses read-only: GET on the library routes listed below, plus
  signing out and changing their own password. Everything else is refused
  on the server, whatever the page shows; a new route is admin-only until
  it's listed here. Answers to a User carry no file paths, folder paths,
  indexer addresses or download links (``scrub``).

The API key (main or named) counts as an admin (Requestarr, scripts), and
so does everyone when sign-in is off, as before roles. "No sign-in on this
network" lets a local address in as an admin too, but someone who is signed
in keeps their own role there.

A session cookie names a user and their ``session_version``. A password
reset or role change bumps the number, which ends that person's sessions
everywhere. Passwords use the same PBKDF2 hashing as before
(``security.hash_password``).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import AuditEvent, User
from .words import tr

log = logging.getLogger(__name__)

ADMIN = "admin"
USER = "user"
ROLES = (ADMIN, USER)

MIN_PASSWORD = 8
MAX_PASSWORD = 256  # never below 64
MAX_NAME = 64
FIRST_NAME = "admin"  # today's account, from migration 4

# What a User may read (GET/HEAD). Anything not listed is admin-only.
USER_READ_PREFIXES = (
    "/api/games",
    "/api/artwork",
    "/api/covers",
    "/api/platforms",
    "/api/collections",
    "/api/franchises",
    "/api/discover",
    "/api/calendar",
    "/api/wanted",
    "/api/history",
    "/api/search",
    "/api/library-folders",
    "/api/retroachievements",
)
USER_READ_EXACT = frozenset(
    {
        "/api/security/status",
        "/api/users/me",
        "/api/system/version",
        "/api/system/url-base",
        "/api/system/wizard/state",
        "/api/system/health",
        "/metrics",  # counts for the Dashboard, no paths
    }
)
# Reads under those prefixes that stay admin-only: they search indexers or
# metadata sites, list or hand out files on disk, or show launch commands.
USER_DENY_SEGMENTS = frozenset(
    {
        "files",
        "releases",
        "search-indexers",
        "search-all",
        "companions",
        "gamelist.xml",
        "launch-command",
    }
)
# What a User may change: only their own sign-in.
USER_WRITE_PATHS = frozenset(
    {
        "/api/security/logout",
        "/api/users/me/password",
        "/api/users/me/language",
    }
)

# Keys taken out of every JSON answer to a User (any depth). A file path
# becomes its file name, so the drawer can still say which file it is.
SCRUB_KEYS = frozenset(
    {
        "path",
        "file_path",
        "content_path",
        "save_path",
        "source_path",
        "library_dir",
        "library_path",
        "data_dir",
        "root",
        "release_url",
        "download_url",
        "info_url",
        "magnet",
        "torrent_url",
        "indexer_url",
        "url",
        "base_url",
        "host",
    }
)


class UserError(ValueError):
    """A request the rules refuse; the message is shown as is."""


@dataclass(frozen=True)
class Who:
    """The caller of one request."""

    id: int | None
    name: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == ADMIN


SYSTEM = Who(None, "system", ADMIN)  # sign-in off, the host shell


def api_key_who(name: str | None = None) -> Who:
    return Who(None, f"API key {name}" if name else "API key", ADMIN)


LOCAL = Who(None, "home network (no sign-in)", ADMIN)


def _under(path: str, prefix: str) -> bool:
    base = prefix.rstrip("/")
    return path == base or path.startswith(base + "/")


def allowed(role: str, method: str, path: str) -> bool:
    """May someone with ``role`` make this request?"""
    if role == ADMIN:
        return True
    if method in ("GET", "HEAD"):
        if path in USER_READ_EXACT:
            return True
        if USER_DENY_SEGMENTS.intersection(path.split("/")):
            return False
        return any(_under(path, p) for p in USER_READ_PREFIXES)
    return path in USER_WRITE_PATHS


def scrub(value):
    """A JSON value with paths, addresses and download links taken out."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in SCRUB_KEYS or k.endswith("_path") or k.endswith("_url") and k not in ("cover_url",):
                if k == "file_path" and isinstance(v, str) and v:
                    out["file_name"] = os.path.basename(v.replace("\\", "/"))
                continue
            out[k] = scrub(v)
        return out
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


# ---- passwords and names ----------------------------------------------------


def check_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise UserError(
            tr("Use at least {MIN_PASSWORD} characters for the password.", MIN_PASSWORD=MIN_PASSWORD)
        )
    if len(password) > MAX_PASSWORD:
        raise UserError(
            tr("Use at most {MAX_PASSWORD} characters for the password.", MAX_PASSWORD=MAX_PASSWORD)
        )


def check_name(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise UserError(tr("Choose a name."))
    if len(name) > MAX_NAME:
        raise UserError(tr("Use at most {MAX_NAME} characters for the name.", MAX_NAME=MAX_NAME))
    return name


def _hash(password: str) -> str:
    from .security import hash_password

    return hash_password(password)


_DUMMY_HASH: str | None = None


def _dummy_hash() -> str:
    """A real hash with today's work factor, checked when a name doesn't
    exist so the timing says nothing about which names do."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = _hash(os.urandom(16).hex())
    return _DUMMY_HASH


# ---- reading ------------------------------------------------------------------


def count_users(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(User)) or 0


def count_admins(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(User).where(User.role == ADMIN)) or 0


def admin_with_password(session: Session) -> bool:
    return bool(session.scalar(select(User.id).where(User.role == ADMIN, User.password_hash != "").limit(1)))


def needs_password(session: Session) -> User | None:
    """The admin whose sign-in ``arcadarr reset-auth`` cleared (or None):
    the sign-in page lets that admin set a new password."""
    return session.scalar(
        select(User).where(User.role == ADMIN, User.password_hash == "").order_by(User.id).limit(1)
    )


def by_name(session: Session, name: str) -> User | None:
    return session.scalar(select(User).where(User.username_key == (name or "").strip().lower()))


def list_users(session: Session) -> list[User]:
    return list(session.scalars(select(User).order_by(User.username_key)))


def _iso(dt: datetime | None) -> str | None:
    return dt.replace(tzinfo=UTC).isoformat() if dt else None


def as_dict(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "role": u.role,
        "created_at": _iso(u.created_at),
        "last_login_at": _iso(u.last_login_at),
        "has_password": bool(u.password_hash),
    }


# ---- sessions -----------------------------------------------------------------


def cookie_payload(u: User) -> dict:
    """What a session cookie carries. ``u`` stays "admin" so the payload
    still reads as before roles to an older build."""
    return {"u": "admin", "uid": u.id, "v": u.session_version}


def from_payload(session: Session, payload: dict | None) -> User | None:
    """The user a valid cookie names, or None when it's ended (version
    bumped), the user is gone, or the user has no password (reset-auth).

    A cookie from before roles (``{"u": "admin"}``, no ``uid``) is good for
    user 1 only while user 1's session_version is still 1: any password
    change or role change ends it."""
    if not isinstance(payload, dict):
        return None
    uid, ver = payload.get("uid"), payload.get("v")
    if uid is None:
        u = session.get(User, 1)
        ok = u is not None and u.session_version == 1
    else:
        u = session.get(User, uid) if isinstance(uid, int) else None
        ok = u is not None and isinstance(ver, int) and u.session_version == ver
    if not ok or not u.password_hash:
        return None
    return u


def authenticate(session: Session, name: str, password: str) -> User | None:
    """The user for this name and password, or None. While there's only one
    user the name may be left empty. The same password work is done for a
    name that doesn't exist, so the timing doesn't say which names do."""
    from .security import verify_password

    name = (name or "").strip()
    u = by_name(session, name) if name else None
    if u is None and not name and count_users(session) == 1:
        u = session.scalar(select(User).limit(1))
    if u is None or not u.password_hash:
        verify_password(password or "", _dummy_hash())
        return None
    if not verify_password(password or "", u.password_hash):
        return None
    u.last_login_at = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    session.commit()
    return u


# ---- changing (each records an event) ----------------------------------------


def record(
    session: Session, actor: Who | str, action: str, target: str | None = None, detail: str | None = None
) -> None:
    """One line in Settings > Users > Recent changes (and the log). Never
    holds a secret."""
    name = actor.name if isinstance(actor, Who) else actor
    session.add(AuditEvent(actor=name, action=action, target=target, detail=detail))
    log.info("event: %s %s %s", name, action, target or "")


def _sync_legacy(u: User) -> None:
    """User 1's password is also the old ``security.password_hash`` setting,
    so going back to an older build never brings back an old password."""
    if u.id != 1:
        return
    from . import runtime_config
    from .security import PASSWORD_HASH_KEY

    if u.password_hash:
        runtime_config.set_value(PASSWORD_HASH_KEY, u.password_hash)
    else:
        runtime_config.delete(PASSWORD_HASH_KEY)


def create_first_admin(session: Session, name: str | None, password: str) -> User:
    """The first-run screen: the first admin. Name "admin" unless one is given."""
    check_password(password)
    name = check_name(name or FIRST_NAME)
    u = User(username=name, username_key=name.lower(), password_hash=_hash(password), role=ADMIN)
    session.add(u)
    session.flush()
    record(session, Who(u.id, u.username, ADMIN), "first admin created", name)
    session.commit()
    _sync_legacy(u)
    _sign_in_on()
    return u


def _sign_in_on() -> None:
    """The first admin stores sign-in as on, so it's never left unset. An
    "off" an admin chose stays."""
    from . import runtime_config, security

    if runtime_config.get_with_fallback(security.AUTH_REQUIRED_KEY) in (None, ""):
        runtime_config.set_value(security.AUTH_REQUIRED_KEY, "true")


def add_user(session: Session, actor: Who, name: str, password: str, role: str = USER) -> User:
    name = check_name(name)
    check_password(password)
    if role not in ROLES:
        raise UserError(tr("Pick Admin or User."))
    if by_name(session, name):
        raise UserError(tr("Someone already has that name."))
    u = User(username=name, username_key=name.lower(), password_hash=_hash(password), role=role)
    session.add(u)
    session.flush()
    record(session, actor, "user added", name, f"role {role}")
    session.commit()
    return u


def _get(session: Session, user_id: int) -> User:
    u = session.get(User, user_id)
    if u is None:
        raise LookupError(tr("That user isn't there any more."))
    return u


def set_role(session: Session, actor: Who, user_id: int, role: str) -> User:
    if role not in ROLES:
        raise UserError(tr("Pick Admin or User."))
    u = _get(session, user_id)
    if u.role == role:
        return u
    if u.role == ADMIN and count_admins(session) <= 1:
        raise UserError(tr("Arcadarr needs at least one admin. Make someone else an admin first."))
    u.role = role
    u.session_version += 1  # signs them out everywhere
    record(session, actor, "role changed", u.username, f"now {role}")
    session.commit()
    return u


def set_password(session: Session, actor: Who, user_id: int, password: str, *, action: str) -> User:
    check_password(password)
    u = _get(session, user_id)
    u.password_hash = _hash(password)
    u.session_version += 1
    record(session, actor, action, u.username)
    session.commit()
    _sync_legacy(u)
    return u


def reset_password(session: Session, actor: Who, user_id: int, password: str) -> User:
    return set_password(session, actor, user_id, password, action="password reset")


def change_own_password(session: Session, user_id: int, current: str, new: str) -> User:
    from .security import verify_password

    u = _get(session, user_id)
    if not verify_password(current or "", u.password_hash):
        # Left English: api/security.py looks for "current password" in it.
        raise UserError("Your current password isn't right.")
    return set_password(session, Who(u.id, u.username, u.role), u.id, new, action="password changed")


def rename(session: Session, actor: Who, user_id: int, name: str) -> User:
    name = check_name(name)
    u = _get(session, user_id)
    other = by_name(session, name)
    if other and other.id != u.id:
        raise UserError(tr("Someone already has that name."))
    old = u.username
    u.username, u.username_key = name, name.lower()
    if old != name:
        record(session, actor, "user renamed", name, f"was {old}")
    session.commit()
    return u


def delete_user(session: Session, actor: Who, user_id: int) -> None:
    u = _get(session, user_id)
    if actor.id is not None and actor.id == u.id:
        raise UserError(tr("You can't delete your own account. Ask another admin."))
    if u.role == ADMIN and count_admins(session) <= 1:
        raise UserError(tr("Arcadarr needs at least one admin, so the last one can't be deleted."))
    name = u.username
    session.delete(u)
    record(session, actor, "user deleted", name)
    session.commit()


def reset_sign_in(session: Session, name: str | None = None) -> User | None:
    """``arcadarr reset-auth``: clear one admin's password (the named one,
    or the first admin), so the sign-in page lets them set a new one.
    Everyone else keeps their password. Returns that admin, or None when
    there's no admin at all (then the first-run screen makes one)."""
    if name:
        u = by_name(session, name)
        if u is None or u.role != ADMIN:
            raise UserError(tr("There's no admin called “{name}”.", name=name))
    else:
        u = session.scalar(select(User).where(User.role == ADMIN).order_by(User.id).limit(1))
    if u is None:
        return None
    u.password_hash = ""
    u.session_version += 1
    record(session, SYSTEM, "sign-in reset", u.username, "from the host (arcadarr reset-auth)")
    session.commit()
    _sync_legacy(u)
    return u


def events(session: Session, limit: int = 200) -> list[dict]:
    rows = session.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit))
    return [
        {
            "id": e.id,
            "at": _iso(e.at),
            "actor": e.actor,
            "action": e.action,
            "target": e.target,
            "detail": e.detail,
        }
        for e in rows
    ]
