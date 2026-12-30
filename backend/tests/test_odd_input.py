"""Odd input to every route in the app's full API description, signed in as an
admin, never answers 500 (after The Vault's 90d0686).

quality.yml's Schemathesis run does this against a running copy, but leaves
out the routes that could end or weaken its own admin (signing in or out,
passwords, changing a user, restoring a backup). Here each route gets its own
fresh database, so those are tried too. For every route: each path and query
parameter, then each body field, gets every value in ODD with the rest left
plausible, and then the body as a whole is replaced by odd bytes. Nothing
reaches the internet: every outside call fails as it would on a copy with no
way out.
"""

from __future__ import annotations

import json
import socket
from urllib.parse import quote

import httpx
import pytest
from fastapi.testclient import TestClient

from arcadarr import runtime_config, security, users
from arcadarr.db import SessionLocal
from arcadarr.main import create_app

ADMIN = {"username": "odd-admin", "password": "odd admin password 1"}
SPEC = create_app().openapi()
COMPONENTS = SPEC.get("components", {}).get("schemas", {})
METHODS = ("get", "post", "put", "patch", "delete")
# Restart and Shut down stop the process; they take no input to vary anyway.
LEFT_OUT = {("post", "/api/system/restart"), ("post", "/api/system/shutdown")}

# quality.yml's full-spec Schemathesis run leaves these out (they can end or
# weaken its own admin), so this file is where they get odd input. Keep the
# two lists the same: test_quality_workflow.py checks it.
SCAN_LEAVES_OUT = {
    ("post", "/api/security/login"),
    ("post", "/api/security/logout"),
    ("post", "/api/security/password"),
    ("post", "/api/users/me/password"),
    ("post", "/api/users/{user_id}/password"),
    ("patch", "/api/users/{user_id}"),
    ("post", "/api/system/backups/{name}/restore"),
}

LONG = "x" * 100_000
ODD = [
    "",
    " ",
    "\x00",
    "a\x00b",
    LONG,
    "😀" * 2000,
    "../../../etc/passwd",
    "%00",
    "<script>alert(1)</script>",
    "'; DROP TABLE users; --",
    -1,
    0,
    2**31,
    2**63,
    10**40,
    -(10**40),
    1.5,
    True,
    None,
    [],
    {},
    ["x"],
    {"a": "b"},
]
# Raw bodies, sent as JSON whatever the route takes.
ODD_BODIES = [
    b"",
    b"not json",
    b"null",
    b"[]",
    b'"x"',
    b"1e999999",
    b"{",
    b'{"a": NaN}',
    b"\xff\xfe\xfd",
    b"[" * 50_000 + b"]" * 50_000,
    b'{"a":' * 20_000 + b"1" + b"}" * 20_000,
]


def _resolve(schema):
    while isinstance(schema, dict) and "$ref" in schema:
        schema = COMPONENTS[schema["$ref"].rsplit("/", 1)[-1]]
    return schema or {}


def plausible(schema, depth=0):
    """A value the route would likely take, so the odd one in its place gets
    past everything else."""
    schema = _resolve(schema)
    if depth > 6:
        return None
    if "enum" in schema:
        return schema["enum"][0]
    if "const" in schema:
        return schema["const"]
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [_resolve(s) for s in schema[key]]
            real = [s for s in options if s.get("type") != "null"] or options
            return plausible(real[0], depth + 1)
    if "allOf" in schema:
        return plausible(schema["allOf"][0], depth + 1)
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        return {name: plausible(sub, depth + 1) for name, sub in schema.get("properties", {}).items()}
    if kind == "array":
        return []
    if kind == "integer":
        return max(int(schema.get("minimum", 1)), 1) if "maximum" not in schema else int(schema.get("minimum", 0))
    if kind == "number":
        return 1.0
    if kind == "boolean":
        return True
    if kind == "string":
        if schema.get("format") == "date":
            return "2001-01-01"
        if schema.get("format") == "date-time":
            return "2001-01-01T00:00:00Z"
        return "a" * max(int(schema.get("minLength", 1)), 1)
    return None


def _operations():
    for path, ops in SPEC["paths"].items():
        for method in METHODS:
            if method in ops and (method, path) not in LEFT_OUT:
                yield pytest.param(method, path, ops[method], id=f"{method.upper()} {path}")


def _no_internet(*args, **kwargs):
    raise httpx.ConnectError("no way out to the internet")


_REAL_CONNECT = socket.socket.connect


def _no_socket(self, address, *args, **kwargs):
    # The event loop's own socket pair (Windows) stays on this machine.
    host = address[0] if isinstance(address, tuple) else ""
    if host in ("127.0.0.1", "::1", "localhost"):
        return _REAL_CONNECT(self, address, *args, **kwargs)
    raise OSError("no way out to the internet")


@pytest.fixture
def world(monkeypatch):
    """An admin signed in (sign-in required), a User, a game and an API key
    to point path parameters at."""
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _no_internet)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _no_internet)
    monkeypatch.setattr(socket.socket, "connect", _no_socket)
    monkeypatch.setenv("ARCADARR_DISABLE_RATE_LIMIT", "1")
    runtime_config.set_value(security.AUTH_REQUIRED_KEY, "true")
    with SessionLocal() as s:
        users.create_first_admin(s, ADMIN["username"], ADMIN["password"])
        member = users.add_user(s, users.SYSTEM, "odd-member", "odd member password 1", users.USER)
        member_id = member.id
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        assert client.post("/api/security/login", json=ADMIN).status_code == 200
        game = client.post("/api/games", json={"title": "Fixture Quest", "platform_slug": "snes"}).json()
        key = client.post("/api/security/api-keys", json={"name": "odd"}).json()
        known = {
            "game_id": game.get("id", 1),
            "gid": game.get("id", 1),
            "slug": "snes",
            "user_id": member_id,
            "key_id": key.get("id", 1),
        }
        yield client, known


def _params(op, where):
    return [p for p in op.get("parameters", []) if p.get("in") == where]


def _url(path, values):
    for name, value in values.items():
        path = path.replace("{" + name + "}", quote(str(value), safe=""))
    return path


def _base_path_values(op, known):
    return {p["name"]: known.get(p["name"], plausible(p.get("schema", {}))) for p in _params(op, "path")}


def _body_schema(op):
    content = op.get("requestBody", {}).get("content", {})
    if "application/json" in content:
        return "json", _resolve(content["application/json"].get("schema", {}))
    if content:
        return next(iter(content)), {}
    return None, {}


def _as_text(value) -> str:
    return value if isinstance(value, str) else json.dumps(value)


@pytest.mark.parametrize(("method", "path", "op"), list(_operations()))
def test_odd_input_never_answers_500(world, method, path, op):
    client, known = world
    path_values = _base_path_values(op, known)
    query = {p["name"]: plausible(p.get("schema", {})) for p in _params(op, "query")}
    kind, schema = _body_schema(op)
    body = plausible(schema) if kind == "json" else None
    crashes = []
    answers = []

    def send(what, path_vals=path_values, params=query, json_body=body, raw=None, content_type=None):
        url = _url(path, path_vals)
        # httpx itself refuses a URL part over 64 KB.
        clean = {k: _as_text(v)[:8000] for k, v in params.items() if v is not None}
        try:
            if raw is not None:
                r = client.request(
                    method, url, params=clean, content=raw, headers={"Content-Type": content_type or "application/json"}
                )
            elif kind == "json" and method != "get":
                r = client.request(method, url, params=clean, json=json_body)
            elif kind:
                r = client.request(method, url, params=clean, content=b"odd", headers={"Content-Type": kind})
            else:
                r = client.request(method, url, params=clean)
        except Exception as e:  # the app raised instead of answering
            crashes.append(f"{what}: {type(e).__name__}: {str(e)[:200]}")
            return
        answers.append(r.status_code)
        if r.status_code >= 500:
            crashes.append(f"{what}: {r.status_code} {r.text[:200]}")
        if r.status_code in (401, 403) and client.get("/api/security/status").json().get("user") is None:
            # A route that ended the admin's own sign-in (signing out, a new
            # password): sign in again so the rest of the run is still tried.
            relog = client.post("/api/security/login", json=ADMIN)
            assert relog.status_code == 200, f"after {what}, signing in again failed: {relog.text}"

    send("plausible input")
    for name in path_values:
        for value in ODD:
            if value is None or value == "":
                continue  # an empty path part is another route
            send(f"path {name}={value!r:.40}", path_vals={**path_values, name: _as_text(value)[:8000]})
    for name in query:
        for value in ODD:
            send(f"query {name}={value!r:.40}", params={**query, name: value})
    if isinstance(body, dict):
        for name in body:
            for value in ODD:
                send(f"body {name}={value!r:.40}", json_body={**body, name: value})
    if kind or method != "get":
        for raw in ODD_BODIES:
            send(f"raw body {raw[:20]!r}", raw=raw, content_type=kind if kind not in (None, "json") else None)
        # Bytes that aren't text, sent as something other than JSON.
        for content_type in ("application/octet-stream", "text/plain"):
            send(f"bytes as {content_type}", raw=b"\xff\xfe", content_type=content_type)
    assert not crashes, "\n".join(crashes[:40])
    # Really tried, not turned away at the door.
    assert set(answers) - {401, 403}, f"every answer was {sorted(set(answers))}"


def test_the_routes_the_scan_leaves_out_are_tried_here():
    tried = {(p.values[0], p.values[1]) for p in _operations()}
    assert SCAN_LEAVES_OUT <= tried, SCAN_LEAVES_OUT - tried


def test_nan_and_infinity_in_a_body_answer_422(client):
    # Python reads these from JSON, and FastAPI's 422 repeats the input: JSON
    # can't hold NaN or infinity, so the answer couldn't be written (a 500).
    for raw in (b'{"username": NaN}', b'{"username": 1e999}', b'{"username": -Infinity}'):
        r = client.post("/api/security/login", content=raw, headers={"Content-Type": "application/json"})
        assert r.status_code == 422, (raw, r.status_code, r.text)
        assert r.json()["detail"], raw


def test_a_422_never_repeats_what_was_typed(client):
    """Only loc, msg and type: no input (a typed password came back) or ctx."""
    r = client.post("/api/security/login", json={"username": ["x"], "password": "typed secret 1"})
    assert r.status_code == 422
    assert "typed secret 1" not in r.text
    for error in r.json()["detail"]:
        assert set(error) == {"loc", "msg", "type"}


def test_a_422_lists_at_most_50_errors():
    from arcadarr.main import MAX_ERRORS, _plain_errors

    errors = [{"type": "t", "loc": ("body", i, True), "msg": "m", "input": float("nan"), "ctx": {}} for i in range(1000)]
    plain = _plain_errors(errors)
    assert MAX_ERRORS == 50 and len(plain) == 50
    assert plain[0] == {"type": "t", "loc": ["body", 0, "True"], "msg": "m"}
