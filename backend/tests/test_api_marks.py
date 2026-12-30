"""/openapi.json says who may call each route (``security`` and
``x-admin-only``), and the running app answers the same: what
.github/scripts/route_guard_check.py asks the quality copy, here in-process."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from arcadarr import runtime_config, security, users
from arcadarr.db import SessionLocal

METHODS = ("get", "post", "put", "patch", "delete")
# Would end the test's own session or stop the app; their guard is the same
# middleware as every other route's.
SKIP = {("post", "/api/system/restart"), ("post", "/api/system/shutdown")}


def _ops(spec):
    return [(m, p, op) for p, item in sorted(spec["paths"].items()) for m, op in item.items() if m in METHODS]


def _sample(path):
    return re.sub(r"\{[^}]+\}", "1", path)


@pytest.fixture
def app_client(monkeypatch):
    from arcadarr.main import create_app

    monkeypatch.setenv("ARCADARR_DISABLE_RATE_LIMIT", "1")
    runtime_config.set_value(security.AUTH_REQUIRED_KEY, "true")
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def _sign_in(client, name, password, role):
    with SessionLocal() as s:
        if users.count_users(s) == 0:
            users.create_first_admin(s, "admin", "first-admin-pass")
        if users.by_name(s, name) is None:
            users.add_user(s, users.SYSTEM, name, password, role)
    r = client.post("/api/security/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text


def test_every_route_is_marked_the_way_the_middleware_decides():
    from arcadarr.main import create_app

    app = create_app()
    spec = app.openapi()
    ops = _ops(spec)
    open_ = {(m, p) for m, p, op in ops if not op.get("security")}
    assert open_ == {
        ("get", "/api/security/status"),
        ("post", "/api/security/login"),
        ("post", "/api/security/logout"),
        ("post", "/api/couch/link/start"),
        ("post", "/api/couch/link/poll"),
        ("get", "/api/system/health"),
    }
    for m, p, op in ops:
        if op.get("security"):  # an open route has nobody to keep out
            assert bool(op.get("x-admin-only")) is not users.allowed(users.USER, m.upper(), _sample(p)), (
                m,
                p,
            )
    assert sum(1 for *_, op in ops if op.get("x-admin-only")) > 100
    # The schemes the marks name exist.
    assert set(spec["components"]["securitySchemes"]) == {"ApiKeyHeader", "ApiKeyQuery", "SessionCookie"}


def test_the_description_needs_sign_in(app_client):
    _sign_in(app_client, "admin", "first-admin-pass", users.ADMIN)
    assert app_client.get("/openapi.json").status_code == 200
    app_client.cookies.clear()
    assert app_client.get("/openapi.json").status_code == 401


def test_signed_out_every_marked_route_answers_401(app_client):
    _sign_in(app_client, "admin", "first-admin-pass", users.ADMIN)
    ops = _ops(app_client.get("/openapi.json").json())
    app_client.cookies.clear()
    wrong = []
    for m, p, op in ops:
        if (m, p) in SKIP:
            continue
        r = app_client.request(m.upper(), _sample(p), json={} if m != "get" else None)
        if op.get("security") and r.status_code != 401 or r.status_code >= 500:
            wrong.append((m, p, r.status_code))
    assert wrong == []


def test_a_member_gets_403_from_every_admin_route_and_reads_the_rest(app_client, sample_game):
    _sign_in(app_client, "admin", "first-admin-pass", users.ADMIN)
    ops = _ops(app_client.get("/openapi.json").json())
    app_client.cookies.clear()
    _sign_in(app_client, "kid", "kid-password", users.USER)
    wrong = []
    for m, p, op in ops:
        if (m, p) in SKIP or not op.get("security"):
            continue
        if op.get("x-admin-only"):
            r = app_client.request(m.upper(), _sample(p), json={} if m != "get" else None)
            if r.status_code != 403:
                wrong.append((m, p, r.status_code))
        elif m == "get":
            r = app_client.get(_sample(p))
            if r.status_code in (401, 403) or r.status_code >= 500:
                wrong.append((m, p, r.status_code))
    assert wrong == []
