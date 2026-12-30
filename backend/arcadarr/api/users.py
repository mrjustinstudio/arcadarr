"""Settings > Users (admins) and My account (everyone signed in).

    GET    /api/users                  people who sign in (admin)
    POST   /api/users                  add someone {username, password, role}
    PATCH  /api/users/{id}             change their name or role
    POST   /api/users/{id}/password    reset their password (signs them out)
    DELETE /api/users/{id}             remove them (never the last admin)
    GET    /api/users/events           recent changes, with who made them
    GET    /api/users/me               who I am
    POST   /api/users/me/password      change my own password

The role checks are in the auth middleware (users.allowed); a User reaches
only the two /me routes here.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import security, users
from ..db import SessionLocal
from ..words import tr

router = APIRouter(prefix="/api/users", tags=["users"])


def who(request: Request) -> users.Who:
    """Who is making this request. The middleware sets it; sign-in off
    counts as an admin (users.SYSTEM)."""
    return getattr(request.state, "who", None) or users.SYSTEM


class UserIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    role: str = users.USER


class UserPatch(BaseModel):
    username: str | None = Field(default=None, max_length=64)
    role: str | None = Field(default=None, max_length=16)


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class OwnPasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


def _fail(e: Exception) -> HTTPException:
    if isinstance(e, LookupError):
        return HTTPException(status_code=404, detail=str(e))
    return HTTPException(status_code=400, detail=str(e))


@router.get("/me")
def me(request: Request) -> dict:
    w = who(request)
    return {"id": w.id, "username": w.name, "role": w.role, "signed_in": w.id is not None}


class LanguageIn(BaseModel):
    # One of languages.CODES, or empty to follow the browser.
    language: str | None = Field(default=None, max_length=16)


@router.put("/me/language")
def my_language(payload: LanguageIn, request: Request) -> dict:
    """The language the pages come in for me. Without an account (sign-in
    off, the API key) there's nowhere to keep it: the page keeps it."""
    from .. import languages
    from ..models import User
    from ..words import tr

    code = (payload.language or "").strip() or None
    if code is not None and code not in languages.CODES:
        raise HTTPException(status_code=422, detail=tr("Arcadarr doesn't come in that language yet."))
    w = who(request)
    if w.id is None:
        return {"language": code, "saved": False}
    with SessionLocal() as s:
        u = s.get(User, w.id)
        if u is None:
            raise HTTPException(status_code=404, detail=tr("No such person."))
        u.language = code
        s.commit()
    return {"language": code, "saved": True}


@router.post("/me/password")
def my_password(payload: OwnPasswordIn, request: Request, response: Response) -> dict:
    """Change my own password. My other sessions end; this one is renewed."""
    w = who(request)
    if w.id is None:
        raise HTTPException(status_code=400, detail=tr("Sign in to change your password."))
    with SessionLocal() as s:
        try:
            u = users.change_own_password(s, w.id, payload.current_password, payload.new_password)
        except users.UserError as e:
            if "current password" in str(e):  # kept English in users.py for this test
                raise HTTPException(status_code=400, detail=tr("Your current password isn't right.")) from e
            raise _fail(e) from e
        from .security import _set_session_cookie

        _set_session_cookie(response, security.issue_session_cookie(u), request)
    return {"ok": True}


@router.get("")
def list_users(request: Request) -> dict:
    me = who(request)
    with SessionLocal() as s:
        rows = [users.as_dict(u) for u in users.list_users(s)]
    return {
        "users": rows,
        "me": me.id,
        # The admin's own name, said before they add a second person (the
        # sign-in page then asks for a name).
        "my_name": me.name if me.id is not None else None,
        "bypass_warning": security.is_local_bypass() and len(rows) > 1,
    }


@router.post("", status_code=201)
def add_user(payload: UserIn, request: Request) -> dict:
    with SessionLocal() as s:
        try:
            u = users.add_user(s, who(request), payload.username, payload.password, payload.role)
        except users.UserError as e:
            raise _fail(e) from e
        return users.as_dict(u)


@router.patch("/{user_id}")
def change_user(user_id: int, payload: UserPatch, request: Request) -> dict:
    with SessionLocal() as s:
        try:
            if payload.username is not None:
                users.rename(s, who(request), user_id, payload.username)
            if payload.role is not None:
                users.set_role(s, who(request), user_id, payload.role)
            return users.as_dict(users._get(s, user_id))
        except (users.UserError, LookupError) as e:
            raise _fail(e) from e


@router.post("/{user_id}/password")
def reset_password(user_id: int, payload: PasswordIn, request: Request) -> dict:
    with SessionLocal() as s:
        try:
            u = users.reset_password(s, who(request), user_id, payload.password)
        except (users.UserError, LookupError) as e:
            raise _fail(e) from e
        return users.as_dict(u)


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: int, request: Request) -> Response:
    with SessionLocal() as s:
        try:
            users.delete_user(s, who(request), user_id)
        except (users.UserError, LookupError) as e:
            raise _fail(e) from e
    return Response(status_code=204)


@router.get("/events")
def events() -> dict:
    with SessionLocal() as s:
        return {"events": users.events(s)}
