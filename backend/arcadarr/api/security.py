"""Authentication endpoints — single-operator forms login + API key.

Endpoints:

    GET  /api/security/status            current auth state (always open)
    POST /api/security/login             {password} → sets session cookie
    POST /api/security/logout            clears session cookie
    POST /api/security/password          {current_password?, new_password}
    GET  /api/security/api-key           returns the API key (signed-in callers only)
    POST /api/security/api-key/rotate    rotates → returns new key
    PUT  /api/security/auth-required     {enabled} master switch
    PUT  /api/security/local-bypass      {enabled} not required for local addresses

The status endpoint is the only one safe to call without credentials —
it lets the frontend decide whether to show the login form. Login,
logout, and the status read live in the auth middleware's allowlist.
Everything else is protected once auth_required is on.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .. import proxy, security, users
from ..login_throttle import LoginThrottle, NameSlowdown
from ..words import keep, tr, tr_n

router = APIRouter(prefix="/api/security", tags=["security"])

COOKIE_MAX_AGE = security.SESSION_DEFAULT_TTL


# ---------- schemas ----------


class StatusOut(BaseModel):
    auth_required: bool
    has_password: bool
    authenticated: bool
    # No admin account yet while sign-in is required: the first-run screen.
    setup_required: bool = False
    # Sign-in not required for local addresses (off by default).
    local_bypass: bool = False
    # Who is signed in (None for the API key, sign-in off, or nobody).
    user: dict | None = None
    # More than one person signs in, so the sign-in page asks for a name.
    name_required: bool = False
    # After reset-auth: this admin may set a new password on the sign-in page.
    reset_for: str | None = None
    # "No sign-in on this network" is on while several people sign in: a
    # role means nothing at home then (Status and Settings > Users warn).
    bypass_warning: bool = False


class LocalBypassIn(BaseModel):
    enabled: bool


class LoginIn(BaseModel):
    # May be left empty while there's only one person who signs in.
    username: str | None = Field(default=None, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeIn(BaseModel):
    new_password: str = Field(min_length=8, max_length=256)
    current_password: str | None = None
    # First run only: the first admin's name ("admin" when empty).
    username: str | None = Field(default=None, max_length=64)


class AuthRequiredIn(BaseModel):
    enabled: bool


class ApiKeyOut(BaseModel):
    api_key: str


# ---------- helpers ----------


def _set_session_cookie(response: Response, token: str, request: Request) -> None:
    response.set_cookie(
        security.SESSION_COOKIE,
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        # Secure only when this request came in over HTTPS (directly or,
        # with ARCADARR_TRUSTED_PROXIES, through a reverse proxy): a
        # Secure cookie would never come back over plain http on the LAN.
        secure=request.url.scheme == "https",
        path="/",
    )


def _throttle(request: Request) -> LoginThrottle:
    throttle = getattr(request.app.state, "login_throttle", None)
    if throttle is None:
        throttle = request.app.state.login_throttle = LoginThrottle()
    return throttle


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _refuse_if_locked(request: Request) -> None:
    wait = _throttle(request).retry_after(_client(request))
    if wait:
        minutes = max(1, (wait + 59) // 60)
        raise HTTPException(
            status_code=429,
            detail=tr_n(
                minutes,
                "Too many wrong passwords. Try again in {n} minute.",
                "Too many wrong passwords. Try again in {n} minutes.",
            ),
            headers={"Retry-After": str(wait)},
        )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(security.SESSION_COOKIE, path="/")


def _signed_in(request: Request) -> bool:
    """A real identity: a session cookie, an API key, or a local address the
    operator's opt-out lets in. Sign-in being off doesn't count."""
    cookie = request.cookies.get(security.SESSION_COOKIE)
    api_key = request.headers.get("x-api-key") or request.query_params.get("api_key")
    if security.authenticate_request(cookie=cookie, api_key=api_key) is not None:
        return True
    return security.local_bypass_applies(proxy.bypass_address(request))


def _is_authenticated(request: Request) -> bool:
    """Best-effort identity check used by endpoints that want to alter
    behavior based on whether the caller is logged in."""
    if not security.is_auth_required():
        return True
    return _signed_in(request)


def _status(request: Request) -> StatusOut:
    from ..db import SessionLocal

    who = security.session_who(request.cookies.get(security.SESSION_COOKIE))
    with SessionLocal() as s:
        n = users.count_users(s)
        reset = users.needs_password(s) if n else None
        from ..models import User

        row = s.get(User, who.id) if who and who.id is not None else None
        language = row.language if row is not None else None
    bypass = security.is_local_bypass()
    return StatusOut(
        auth_required=security.is_auth_required(),
        has_password=security.has_password(),
        authenticated=_is_authenticated(request),
        setup_required=security.needs_setup(),
        local_bypass=bypass,
        user={"id": who.id, "username": who.name, "role": who.role, "language": language} if who else None,
        name_required=n > 1,
        reset_for=reset.username if reset is not None else None,
        bypass_warning=bypass and n > 1,
    )


# ---------- endpoints ----------


@router.get("/status", response_model=StatusOut)
def status(request: Request) -> StatusOut:
    return _status(request)


def _names(request: Request) -> NameSlowdown:
    slow = getattr(request.app.state, "login_names", None)
    if slow is None:
        slow = request.app.state.login_names = NameSlowdown()
    return slow


WRONG = keep("Wrong name or password.")


@router.post("/login")
async def login(payload: LoginIn, request: Request, response: Response) -> dict:
    from ..db import SessionLocal

    if not await run_in_threadpool(security.anyone_can_sign_in):
        raise HTTPException(status_code=400, detail=tr("No password configured."))
    _refuse_if_locked(request)
    name = (payload.username or "").strip()
    # Wrong passwords for a name slow its next tries down; they never lock
    # it, so a stranger guessing can't keep its owner out.
    wait = _names(request).delay(name)
    if wait:
        await asyncio.sleep(wait)

    def check():
        with SessionLocal() as s:
            if name == "" and users.count_users(s) > 1:
                # Same work, no answer: a name longer than any name can be is
                # never found (not a NUL, which Postgres can't be sent).
                users.authenticate(s, "-" * (users.MAX_NAME + 1), payload.password)
                return None
            u = users.authenticate(s, name, payload.password)
            return (security.issue_session_cookie(u), u.username) if u else None

    signed = await run_in_threadpool(check)
    if signed is None:
        _throttle(request).failed(_client(request))
        _names(request).failed(name)
        raise HTTPException(status_code=401, detail=tr(WRONG))
    _throttle(request).succeeded(_client(request))
    _names(request).succeeded(name)
    _set_session_cookie(response, signed[0], request)
    return {"ok": True, "username": signed[1]}


@router.post("/logout")
def logout(response: Response) -> dict:
    _clear_session_cookie(response)
    return {"ok": True}


@router.post("/password")
def change_password(payload: PasswordChangeIn, request: Request, response: Response) -> dict:
    """The first-run screen (no admin yet: make the first one), or after
    ``arcadarr reset-auth`` (that admin sets a new password). Otherwise it
    changes the signed-in person's own password, which needs the current
    one (POST /api/users/me/password does the same)."""
    from ..db import SessionLocal

    with SessionLocal() as s:
        security._ensure_users(s)
        try:
            who = security.session_who(request.cookies.get(security.SESSION_COOKIE))
            if users.count_users(s) == 0:
                u = users.create_first_admin(s, payload.username, payload.new_password)
            elif who is None and (reset := users.needs_password(s)) is not None:
                # Someone signed in changes their own password below, even
                # while another admin's sign-in is reset.
                u = users.set_password(
                    s, users.SYSTEM, reset.id, payload.new_password, action="password set after reset"
                )
            else:
                target = who.id if who is not None and who.id is not None else 1
                _refuse_if_locked(request)
                try:
                    u = users.change_own_password(
                        s, target, payload.current_password or "", payload.new_password
                    )
                except users.UserError as e:
                    if "current password" in str(e):
                        _throttle(request).failed(_client(request))
                        raise HTTPException(
                            status_code=401, detail=tr("Current password is incorrect.")
                        ) from e
                    raise
        except users.UserError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        # Stay signed in after setting or changing it (the old sessions end).
        _set_session_cookie(response, security.issue_session_cookie(u), request)
    return {"ok": True}


# The API key is a stored secret: it's only shown to a signed-in caller,
# even when sign-in is off for the rest of the app.
NOT_SIGNED_IN = keep("Sign in to see the API key (set a password in Settings > Security first).")


@router.get("/api-key", response_model=ApiKeyOut)
def get_api_key(request: Request) -> ApiKeyOut:
    if not _signed_in(request):
        raise HTTPException(status_code=401, detail=tr(NOT_SIGNED_IN))
    return ApiKeyOut(api_key=security.get_or_create_api_key())


@router.post("/api-key/rotate", response_model=ApiKeyOut)
def rotate(request: Request) -> ApiKeyOut:
    if not _signed_in(request):
        raise HTTPException(status_code=401, detail=tr(NOT_SIGNED_IN))
    return ApiKeyOut(api_key=security.rotate_api_key())


@router.put("/local-bypass", response_model=StatusOut)
def set_local_bypass(payload: LocalBypassIn, request: Request) -> StatusOut:
    """Sign-in not required for local addresses (loopback and private
    networks). Off by default; needs an admin account to turn on."""
    if payload.enabled and not security.has_password():
        raise HTTPException(status_code=400, detail=tr("Set a password first."))
    security.set_local_bypass(payload.enabled)
    return _status(request)


@router.put("/auth-required", response_model=StatusOut)
def set_required(payload: AuthRequiredIn, request: Request) -> StatusOut:
    """Toggle the master auth switch. Refused when no password is set
    AND enabled=True (would lock the operator out)."""
    try:
        security.set_auth_required(payload.enabled)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _status(request)


# ---------- named API keys ----------


from datetime import datetime as _dt  # noqa: E402


class ApiKeyOutNamed(BaseModel):
    id: int
    name: str
    key_prefix: str
    revoked: bool
    created_at: _dt
    last_used_at: _dt | None = None


class ApiKeyCreated(ApiKeyOutNamed):
    key: str  # plaintext, shown once


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)


@router.get("/api-keys", response_model=list[ApiKeyOutNamed])
def list_named_keys(request: Request) -> list[ApiKeyOutNamed]:
    if security.is_auth_required() and not _is_authenticated(request):
        raise HTTPException(status_code=401, detail=tr("Authentication required."))
    from ..services import api_keys as _ak

    return [ApiKeyOutNamed(**row) for row in _ak.list_keys()]


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201)
def create_named_key(payload: ApiKeyCreate, request: Request) -> ApiKeyCreated:
    if security.is_auth_required() and not _is_authenticated(request):
        raise HTTPException(status_code=401, detail=tr("Authentication required."))
    from ..services import api_keys as _ak

    try:
        created = _ak.create_key(payload.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return ApiKeyCreated(
        id=created["id"],
        name=created["name"],
        key=created["key"],
        key_prefix=created["key_prefix"],
        revoked=False,
        created_at=created["created_at"],
        last_used_at=None,
    )


@router.post("/api-keys/{key_id}/revoke", response_model=ApiKeyOutNamed)
def revoke_named_key(key_id: int, request: Request) -> ApiKeyOutNamed:
    if security.is_auth_required() and not _is_authenticated(request):
        raise HTTPException(status_code=401, detail=tr("Authentication required."))
    from ..services import api_keys as _ak

    if not _ak.revoke(key_id):
        raise HTTPException(status_code=404, detail=tr("Key not found."))
    return next(ApiKeyOutNamed(**r) for r in _ak.list_keys() if r["id"] == key_id)


@router.delete("/api-keys/{key_id}", status_code=204)
def delete_named_key(key_id: int, request: Request) -> None:
    if security.is_auth_required() and not _is_authenticated(request):
        raise HTTPException(status_code=401, detail=tr("Authentication required."))
    from ..services import api_keys as _ak

    if not _ak.delete(key_id):
        raise HTTPException(status_code=404, detail=tr("Key not found."))
