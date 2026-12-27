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
#   - One operator. No multi-user. ``security.password_hash`` either
#     exists (forms login is possible) or doesn't (login refused).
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


def has_password() -> bool:
    from . import runtime_config

    raw = runtime_config.get_with_fallback(PASSWORD_HASH_KEY)
    return bool(raw)


def set_password(plaintext: str) -> None:
    if not plaintext or len(plaintext) < 8:
        raise ValueError("Password must be at least 8 characters.")
    from . import runtime_config

    runtime_config.set_value(PASSWORD_HASH_KEY, hash_password(plaintext))


def verify_password_setting(plaintext: str) -> bool:
    from . import runtime_config

    stored = runtime_config.get_with_fallback(PASSWORD_HASH_KEY)
    if not isinstance(stored, str) or not stored:
        return False
    return verify_password(plaintext, stored)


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


def keep_existing_install_open() -> bool:
    """Installs from before 0.11 had sign-in off unless the operator turned
    it on. Keep them that way: when the switch was never set and the
    install already has data, store "false" so nothing changes for them.
    Returns True when it did."""
    from . import runtime_config

    raw = runtime_config.get_with_fallback(AUTH_REQUIRED_KEY)
    if raw not in (None, ""):
        return False
    if not _has_existing_data():
        return False
    runtime_config.set_value(AUTH_REQUIRED_KEY, "false")
    return True


def _has_existing_data() -> bool:
    from sqlalchemy import func, select

    from . import runtime_config
    from .db import SessionLocal
    from .models import Game

    if runtime_config.get_with_fallback(PASSWORD_HASH_KEY) or runtime_config.get_with_fallback(API_KEY_KEY):
        return True
    if runtime_config.get_with_fallback("setup.completed_at"):
        return True
    with SessionLocal() as s:
        return (s.scalar(select(func.count()).select_from(Game)) or 0) > 0


def set_auth_required(enabled: bool) -> None:
    """Flip the master auth switch. Refuses to enable when no password
    has been set — that would lock the operator out of the UI with no
    recovery path short of ``arcadarr reset-auth``."""
    if enabled and not has_password():
        raise ValueError("Set a password before enabling auth_required, or you'll lock yourself out.")
    from . import runtime_config

    runtime_config.set_value(AUTH_REQUIRED_KEY, "true" if enabled else "false")


SESSION_COOKIE = "arcadarr_session"


def issue_session_cookie() -> str:
    """Sign a fresh session for the single operator. The payload is
    deliberately minimal — there's only one user."""
    secret = get_or_create_session_secret()
    return sign_session({"u": "admin"}, secret)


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
    if cookie:
        secret = get_or_create_session_secret()
        if verify_session(cookie, secret) is not None:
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


def reset_auth_state() -> None:
    """Forgotten-password recovery, for the ``arcadarr reset-auth`` CLI.

    Wipes the password, API key, local-address opt-out and session secret,
    and stores sign-in as required. Storing "true" (not deleting the key)
    matters: with the key gone, the next start would take this install for
    one from before 0.11 and turn sign-in off (see
    keep_existing_install_open). With it set, the app goes back to the
    "create your admin account" screen."""
    from . import runtime_config

    for key in (
        PASSWORD_HASH_KEY,
        API_KEY_KEY,
        LOCAL_BYPASS_KEY,
        SESSION_SECRET_KEY,
    ):
        runtime_config.delete(key)
    runtime_config.set_value(AUTH_REQUIRED_KEY, "true")
