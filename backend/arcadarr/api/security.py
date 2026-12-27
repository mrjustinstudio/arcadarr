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

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import proxy, security
from ..login_throttle import LoginThrottle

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


class LocalBypassIn(BaseModel):
    enabled: bool


class LoginIn(BaseModel):
    password: str = Field(min_length=1)


class PasswordChangeIn(BaseModel):
    new_password: str = Field(min_length=8)
    current_password: str | None = None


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
            detail=f"Too many wrong passwords. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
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
    return StatusOut(
        auth_required=security.is_auth_required(),
        has_password=security.has_password(),
        authenticated=_is_authenticated(request),
        setup_required=security.needs_setup(),
        local_bypass=security.is_local_bypass(),
    )


# ---------- endpoints ----------


@router.get("/status", response_model=StatusOut)
def status(request: Request) -> StatusOut:
    return _status(request)


@router.post("/login")
def login(payload: LoginIn, request: Request, response: Response) -> dict:
    if not security.has_password():
        raise HTTPException(status_code=400, detail="No password configured.")
    _refuse_if_locked(request)
    if not security.verify_password_setting(payload.password):
        # Constant-time inside verify_password keeps timing differences down.
        _throttle(request).failed(_client(request))
        raise HTTPException(status_code=401, detail="Invalid password.")
    _throttle(request).succeeded(_client(request))
    token = security.issue_session_cookie()
    _set_session_cookie(response, token, request)
    return {"ok": True}


@router.post("/logout")
def logout(response: Response) -> dict:
    _clear_session_cookie(response)
    return {"ok": True}


@router.post("/password")
def change_password(payload: PasswordChangeIn, request: Request, response: Response) -> dict:
    """Set or change the operator password. First-set (no current
    password yet) is allowed without verification — anything else
    requires the current password to prevent CSRF-style takeover."""
    if security.has_password():
        _refuse_if_locked(request)
        if not payload.current_password or not security.verify_password_setting(payload.current_password):
            _throttle(request).failed(_client(request))
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
    try:
        security.set_password(payload.new_password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    # Issue a fresh session so the operator stays logged in after the
    # password change.
    if security.is_auth_required() or _is_authenticated(request):
        _set_session_cookie(response, security.issue_session_cookie(), request)
    return {"ok": True}


# The API key is a stored secret: it's only shown to a signed-in caller,
# even when sign-in is off for the rest of the app.
NOT_SIGNED_IN = "Sign in to see the API key (set a password in Settings > Security first)."


@router.get("/api-key", response_model=ApiKeyOut)
def get_api_key(request: Request) -> ApiKeyOut:
    if not _signed_in(request):
        raise HTTPException(status_code=401, detail=NOT_SIGNED_IN)
    return ApiKeyOut(api_key=security.get_or_create_api_key())


@router.post("/api-key/rotate", response_model=ApiKeyOut)
def rotate(request: Request) -> ApiKeyOut:
    if not _signed_in(request):
        raise HTTPException(status_code=401, detail=NOT_SIGNED_IN)
    return ApiKeyOut(api_key=security.rotate_api_key())


@router.put("/local-bypass", response_model=StatusOut)
def set_local_bypass(payload: LocalBypassIn, request: Request) -> StatusOut:
    """Sign-in not required for local addresses (loopback and private
    networks). Off by default; needs an admin account to turn on."""
    if payload.enabled and not security.has_password():
        raise HTTPException(status_code=400, detail="Set a password first.")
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
        raise HTTPException(status_code=401, detail="Authentication required.")
    from ..services import api_keys as _ak

    return [ApiKeyOutNamed(**row) for row in _ak.list_keys()]


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201)
def create_named_key(payload: ApiKeyCreate, request: Request) -> ApiKeyCreated:
    if security.is_auth_required() and not _is_authenticated(request):
        raise HTTPException(status_code=401, detail="Authentication required.")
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
        raise HTTPException(status_code=401, detail="Authentication required.")
    from ..services import api_keys as _ak

    if not _ak.revoke(key_id):
        raise HTTPException(status_code=404, detail="Key not found.")
    return next(ApiKeyOutNamed(**r) for r in _ak.list_keys() if r["id"] == key_id)


@router.delete("/api-keys/{key_id}", status_code=204)
def delete_named_key(key_id: int, request: Request) -> None:
    if security.is_auth_required() and not _is_authenticated(request):
        raise HTTPException(status_code=401, detail="Authentication required.")
    from ..services import api_keys as _ak

    if not _ak.delete(key_id):
        raise HTTPException(status_code=404, detail="Key not found.")
