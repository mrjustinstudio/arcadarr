"""Auth primitives — password hashing, signed sessions, API key generation.

- ``hash_password`` / ``verify_password`` — PBKDF2-SHA256, 200k iterations,
  16-byte salt. Hashes are stored in a self-describing string format so the
  iteration count can be raised later without breaking older hashes.
- ``generate_api_key`` — 40 hex chars (160 bits of entropy).
- ``sign_session`` / ``verify_session`` — HMAC-SHA256 over a base64url-encoded
  JSON body with a built-in expiry. No external dependency.
- ``get_or_create_session_secret`` — server-side HMAC secret persisted via
  ``runtime_config`` so signed cookies survive restarts.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from typing import Any

from .words import tr

PBKDF2_ITERATIONS = 200_000
PBKDF2_DIGEST = "sha256"
SALT_BYTES = 16
API_KEY_BYTES = 20  # 40 hex chars = 160 bits
SESSION_DEFAULT_TTL = 60 * 60 * 24 * 30  # 30 days

# runtime_config keys
SESSION_SECRET_KEY = "security.session_secret"
PASSWORD_HASH_KEY = "security.password_hash"
API_KEY_KEY = "security.api_key"
AUTH_REQUIRED_KEY = "security.auth_required"
# Radarr-style opt-out: sign-in not required for local addresses. Off.
LOCAL_BYPASS_KEY = "security.local_bypass"


# ---------- password hashing ----------


def hash_password(password: str) -> str:
    """Return ``pbkdf2_sha256$ITERS$SALT_HEX$DERIVED_HEX``."""
    salt = secrets.token_bytes(SALT_BYTES)
    derived = hashlib.pbkdf2_hmac(PBKDF2_DIGEST, password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${derived.hex()}"


def verify_password(password: str, hashed: str) -> bool:
    try:
        algo, iters_str, salt_hex, derived_hex = hashed.split("$")
        iters = int(iters_str)
    except (ValueError, AttributeError):
        return False
    if algo != "pbkdf2_sha256":
        return False
    derived = hashlib.pbkdf2_hmac(PBKDF2_DIGEST, password.encode("utf-8"), bytes.fromhex(salt_hex), iters)
    return hmac.compare_digest(derived.hex(), derived_hex)


# ---------- API key ----------


def generate_api_key() -> str:
    """40-char hex string. 160 bits of entropy."""
    return secrets.token_hex(API_KEY_BYTES)


# ---------- session cookies ----------


def _b64u_encode(data: bytes) -> str:
    return urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(s: str) -> bytes:
    pad = (4 - len(s) % 4) % 4
    return urlsafe_b64decode(s + "=" * pad)


def sign_session(
    payload: dict[str, Any],
    secret: str,
    *,
    ttl_seconds: int = SESSION_DEFAULT_TTL,
    now: float | None = None,
) -> str:
    """Return ``BODY.SIG`` where BODY is base64url(JSON{payload, exp})."""
    issued = int(now if now is not None else time.time())
    body = {"p": payload, "exp": issued + ttl_seconds}
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body_b64 = _b64u_encode(raw)
    sig = hmac.new(secret.encode("utf-8"), body_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{body_b64}.{_b64u_encode(sig)}"


def verify_session(
    token: str | None,
    secret: str,
    *,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Return the payload if the token is valid and unexpired, else None."""
    if not token or "." not in token:
        return None
    try:
        body_b64, sig_b64 = token.split(".", 1)
    except ValueError:
        return None
    expected = hmac.new(secret.encode("utf-8"), body_b64.encode("ascii"), hashlib.sha256).digest()
    try:
        actual = _b64u_decode(sig_b64)
    except Exception:
        return None
    if not hmac.compare_digest(expected, actual):
        return None
    try:
        body = json.loads(_b64u_decode(body_b64).decode("utf-8"))
    except Exception:
        return None
    exp = body.get("exp", 0)
    current = int(now if now is not None else time.time())
    if not isinstance(exp, int) or exp < current:
        return None
    return body.get("p")


def get_or_create_session_secret() -> str:
    """Lazily mint and persist a 64-hex-char HMAC secret for cookies."""
    from . import runtime_config

    existing = runtime_config.get_with_fallback(SESSION_SECRET_KEY)
    if isinstance(existing, str) and len(existing) >= 32:
        return existing
    new_secret = secrets.token_hex(32)
    runtime_config.set_value(SESSION_SECRET_KEY, new_secret)
    return new_secret


# ---------- high-level auth state ----------
#
# These wrap ``runtime_config`` reads/writes so the rest of the app
# doesn't need to know which key holds which value. The model is:
#
#   - People who sign in are the ``users`` table (arcadarr/users.py: Admin
#     and User). User 1's password is also kept in the old
#     ``security.password_hash`` setting, so an older build still signs in.
#   - One API key, lazily minted on first read so external clients
#     have something to use immediately. Rotatable on demand.
#   - One master switch ``security.auth_required``. Unset means True:
#     a fresh install shows "create your admin account" and nothing else
#     works until a password exists. False (set on purpose in Settings, or
#     kept for installs from before 0.11) leaves every endpoint open.
#     When on, the auth middleware gates /api/*, /docs and /ws/events
#     behind a session cookie OR API key.
#   - ``security.local_bypass`` (off): requests from loopback and private
#     addresses skip sign-in, like Radarr's "disabled for local addresses".


def _ensure_users(session) -> None:
    """An install whose account is only the old setting (no users row yet,
    e.g. written by an older build after migration 4): make it user 1."""
    from . import runtime_config
    from .models import User
    from .users import ADMIN, FIRST_NAME

    if session.query(User.id).limit(1).first() is not None:
        return
    legacy = runtime_config.get_with_fallback(PASSWORD_HASH_KEY)
    if not isinstance(legacy, str) or not legacy:
        return
    # session_version 1 on purpose, as migration 4 does: the cookies from
    # before roles name no user and are good for user 1 at version 1.
    session.add(
        User(
            id=1,
            username=FIRST_NAME,
            username_key=FIRST_NAME,
            password_hash=legacy,
            role=ADMIN,
            session_version=1,
        )
    )
    session.commit()


def has_password() -> bool:
    """An admin who can sign in exists."""
    from .db import SessionLocal
    from .users import admin_with_password

    with SessionLocal() as s:
        _ensure_users(s)
        return admin_with_password(s)


def awaiting_password() -> bool:
    """Sign-in is required and an admin has no password: the first run, or
    after ``arcadarr reset-auth``. The sign-in page sets it."""
    if not is_auth_required():
        return False
    from .db import SessionLocal
    from .users import count_users, needs_password

    with SessionLocal() as s:
        _ensure_users(s)
        return count_users(s) == 0 or needs_password(s) is not None


def anyone_can_sign_in() -> bool:
    """Someone has a password (after reset-auth the other people keep
    theirs and can still sign in while the admin sets a new one)."""
    from .db import SessionLocal
    from .models import User

    with SessionLocal() as s:
        _ensure_users(s)
        return s.query(User.id).filter(User.password_hash != "").limit(1).first() is not None


def set_password(plaintext: str) -> None:
    """Set user 1's password (the first-run screen, older callers). Makes
    user 1, "admin", when there's nobody yet."""
    if not plaintext or len(plaintext) < 8:
        raise ValueError(tr("Password must be at least 8 characters."))
    from .db import SessionLocal
    from .models import User
    from .users import SYSTEM, UserError, create_first_admin
    from .users import set_password as _set

    with SessionLocal() as s:
        _ensure_users(s)
        try:
            if s.get(User, 1) is None:
                create_first_admin(s, None, plaintext)
            else:
                _set(s, SYSTEM, 1, plaintext, action="password set")
        except UserError as e:
            raise ValueError(str(e)) from e


def verify_password_setting(plaintext: str) -> bool:
    """Is this user 1's password?"""
    from .db import SessionLocal
    from .models import User

    with SessionLocal() as s:
        _ensure_users(s)
        u = s.get(User, 1)
        return bool(u and u.password_hash) and verify_password(plaintext, u.password_hash)


def get_or_create_api_key() -> str:
    from . import runtime_config

    existing = runtime_config.get_with_fallback(API_KEY_KEY)
    if isinstance(existing, str) and len(existing) == 40:
        return existing
    new_key = generate_api_key()
    runtime_config.set_value(API_KEY_KEY, new_key)
    return new_key


def rotate_api_key() -> str:
    from . import runtime_config

    new_key = generate_api_key()
    runtime_config.set_value(API_KEY_KEY, new_key)
    return new_key


def constant_time_api_key_match(presented: str | None) -> bool:
    """Compare a presented API key to the stored one in constant time.
    Returns False when no key is configured."""
    if not presented:
        return False
    from . import runtime_config

    stored = runtime_config.get_with_fallback(API_KEY_KEY)
    if not isinstance(stored, str) or not stored:
        return False
    return hmac.compare_digest(stored, presented)


def is_auth_required() -> bool:
    from . import runtime_config

    raw = runtime_config.get_with_fallback(AUTH_REQUIRED_KEY)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str) and raw.strip():
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    # Never set: sign-in is required (a fresh install).
    return True


def needs_setup() -> bool:
    """Sign-in is required but there's no admin account yet: the first-run
    "create your admin account" screen."""
    return is_auth_required() and not has_password()


def is_local_bypass() -> bool:
    from . import runtime_config

    raw = runtime_config.get_with_fallback(LOCAL_BYPASS_KEY)
    if isinstance(raw, bool):
        return raw
    return isinstance(raw, str) and raw.strip().lower() in {"1", "true", "yes", "on"}


def set_local_bypass(enabled: bool) -> None:
    from . import runtime_config

    runtime_config.set_value(LOCAL_BYPASS_KEY, "true" if enabled else "false")


# What counts as a local address for the opt-out. Written out rather than
# ipaddress's is_private, which also counts documentation and other
# reserved ranges.
_LOCAL_NETS = (
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "::1/128",
    "fc00::/7",
    "fe80::/10",
)


def is_local_address(host: str | None) -> bool:
    """Loopback, private (RFC 1918 / ULA) or link-local."""
    import ipaddress

    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return host == "localhost"
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in ipaddress.ip_network(net) for net in _LOCAL_NETS)


def local_bypass_applies(host: str | None) -> bool:
    """The opt-out lets this caller in: it's on, an account exists, and the
    caller's address is local."""
    return is_local_bypass() and has_password() and is_local_address(host)


SIGN_IN_BACK_ON_KEY = "security.sign_in_back_on"


def turn_sign_in_back_on_once() -> bool:
    """0.11.0 saved sign-in as off at the second start of a new install, so
    a stored "false" from before this can't be told from someone turning it
    off. Turn it back on once per install; the marker keeps a later "off"
    chosen on purpose. Runs at every start and after a restore (an older
    backup has no marker). Returns True when it turned sign-in back on."""
    from . import runtime_config

    if runtime_config.get_with_fallback(SIGN_IN_BACK_ON_KEY):
        return False
    turned = not is_auth_required()
    if turned:
        runtime_config.set_value(AUTH_REQUIRED_KEY, "true")
    runtime_config.set_value(SIGN_IN_BACK_ON_KEY, "1")
    return turned


def set_auth_required(enabled: bool) -> None:
    """Flip the master auth switch. Refuses to enable when no password
    has been set — that would lock the operator out of the UI with no
    recovery path short of ``arcadarr reset-auth``."""
    if enabled and not has_password():
        raise ValueError(tr("Set a password before enabling auth_required, or you'll lock yourself out."))
    from . import runtime_config

    runtime_config.set_value(AUTH_REQUIRED_KEY, "true" if enabled else "false")


SESSION_COOKIE = "arcadarr_session"


def issue_session_cookie(user=None) -> str:
    """Sign a fresh session for ``user`` (a users.User; user 1 when
    omitted). The cookie names the user and their session_version."""
    from .db import SessionLocal
    from .models import User
    from .users import cookie_payload

    secret = get_or_create_session_secret()
    if user is None:
        with SessionLocal() as s:
            user = s.get(User, 1)
            if user is None:
                raise ValueError(tr("There's no account to sign in to yet."))
            return sign_session(cookie_payload(user), secret)
    return sign_session(cookie_payload(user), secret)


def session_who(cookie: str | None):
    """The signed-in person a session cookie names (users.Who), or None when
    the cookie is bad, expired, or ended by a password reset, role change or
    reset-auth."""
    if not cookie:
        return None
    payload = verify_session(cookie, get_or_create_session_secret())
    if payload is None:
        return None
    from .db import SessionLocal
    from .users import Who, from_payload

    with SessionLocal() as s:
        u = from_payload(s, payload)
        return Who(u.id, u.username, u.role) if u else None


def request_who(*, cookie: str | None, api_key: str | None, host: str | None = None):
    """Who is calling (users.Who), or None when nobody is signed in.

    A signed-in person keeps their own role, even on a local address with
    "no sign-in on this network" on. Then an API key (an admin), then the
    local-address opt-out (an admin)."""
    who = session_who(cookie)
    if who is not None:
        return who
    if api_key:
        from .users import api_key_who

        if constant_time_api_key_match(api_key):
            return api_key_who()
        try:
            from .services.api_keys import authenticate as _named_auth

            name = _named_auth(api_key)
            if name:
                return api_key_who(name if isinstance(name, str) else None)
        except Exception:
            pass
    if host is not None and local_bypass_applies(host):
        from .users import LOCAL

        return LOCAL
    return None


def authenticate_request(
    *,
    cookie: str | None,
    api_key: str | None,
) -> str | None:
    """Return ``"session"`` / ``"api_key"`` when the caller is
    authenticated, ``None`` otherwise.

    Three API-key paths, tried in order:
    - Legacy single key in ``runtime_config[security.api_key]``
    - Named keys in the ``ApiKey`` table (preferred; stamps last_used_at)
    """
    if cookie and session_who(cookie) is not None:
        return "session"
    if api_key:
        if constant_time_api_key_match(api_key):
            return "api_key"
        try:
            from .services.api_keys import authenticate as _named_auth

            if _named_auth(api_key):
                return "api_key"
        except Exception:
            pass
    return None


def reset_auth_state(name: str | None = None) -> str | None:
    """Forgotten-password recovery, for the ``arcadarr reset-auth`` CLI.

    Clears one admin's password (``name``, or the first admin), so the
    sign-in page lets them set a new one; everyone else keeps theirs and
    stays signed in. Also wipes the API key and the local-address opt-out,
    and stores sign-in as required. Storing "true" (not deleting the key)
    keeps it explicit. Returns the admin's name, or None when
    there's no account at all (the first-run screen makes one).
    Raises users.UserError for a name that isn't an admin."""
    from . import runtime_config
    from .db import SessionLocal
    from .users import reset_sign_in

    with SessionLocal() as s:
        _ensure_users(s)
        u = reset_sign_in(s, name)
        who = u.username if u else None
    for key in (API_KEY_KEY, LOCAL_BYPASS_KEY):
        runtime_config.delete(key)
    if who is None:
        runtime_config.delete(PASSWORD_HASH_KEY)
    runtime_config.set_value(AUTH_REQUIRED_KEY, "true")
    return who
