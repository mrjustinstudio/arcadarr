"""A whole number past what SQLite holds (2**63 - 1), sent as an id in the
path, a query value or a JSON body field, on every route that takes one. It
can never match a row or be saved, so the answer is a 422 or a 404, never a
500 ("Python int too large to convert to SQLite INTEGER")."""

from __future__ import annotations

import re

import pytest

from arcadarr.main import create_app

BIG = 2**63
SPEC = create_app().openapi()


@pytest.fixture
def client():
    """Answers a server error as a 500 instead of raising it, so each test
    lists every route that fails."""
    from fastapi.testclient import TestClient

    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def _resolve(schema: dict) -> dict:
    while "$ref" in schema:
        schema = SPEC["components"]["schemas"][schema["$ref"].rsplit("/", 1)[-1]]
    return schema


def _whole(schema: dict) -> bool:
    schema = _resolve(schema)
    kinds = {schema.get("type")} | {_resolve(a).get("type") for a in schema.get("anyOf", [])}
    return "integer" in kinds


def _ops():
    for path, ops in SPEC["paths"].items():
        for method, op in ops.items():
            if method in ("get", "post", "put", "patch", "delete"):
                yield method, path, op


def _cases() -> list[tuple[str, str, str, str]]:
    out = []
    for method, path, op in _ops():
        for p in op.get("parameters", []):
            if p["in"] in ("path", "query") and _whole(p.get("schema", {})):
                out.append((method, path, p["in"], p["name"]))
        body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
        if body:
            for name, prop in (_resolve(body).get("properties") or {}).items():
                if _whole(prop):
                    out.append((method, path, "body", name))
    return out


CASES = _cases()


def _send(client, method, path, where, name, value=BIG, **kw):
    url = re.sub(r"\{(\w+)\}", lambda m: str(value) if (where, name) == ("path", m.group(1)) else "1", path)
    params = {name: value} if where == "query" else None
    body = {name: value} if where == "body" else {}
    return client.request(method.upper(), url, params=params, json=body, **kw)


def test_there_are_routes_to_check():
    # The ids in paths, offsets and game_id in queries, sizes in bodies.
    assert {w for _, _, w, _ in CASES} == {"path", "query", "body"} and len(CASES) > 60


def test_a_too_big_number_is_never_a_500(client):
    failed = [
        f"{m.upper()} {p} ({w} {n}): {r.status_code}"
        for m, p, w, n in CASES
        if (r := _send(client, m, p, w, n)).status_code >= 500
    ]
    assert not failed, failed


def test_nor_a_too_small_one(client):
    failed = [
        f"{m.upper()} {p} ({w} {n}): {r.status_code}"
        for m, p, w, n in CASES
        if (r := _send(client, m, p, w, n, value=-(2**63) - 1)).status_code >= 500
    ]
    assert not failed, failed


def test_the_answer_says_what_went_wrong_in_the_callers_language(client):
    r = client.get(f"/api/quality/{BIG}")
    assert r.status_code == 422
    assert r.json() == {"detail": "A number is too big. Whole numbers go up to 9223372036854775807."}
    r = client.get(f"/api/quality/{BIG}", headers={"Accept-Language": "de"})
    assert r.status_code == 422 and r.json()["detail"].startswith("Eine Zahl ist zu groß.")


def test_the_largest_number_sqlite_holds_is_still_a_plain_not_found(client):
    r = client.get(f"/api/quality/{2**63 - 1}")
    assert r.status_code == 404
