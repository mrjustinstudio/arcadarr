"""Every PATCH and PUT with a JSON body, sent null for each field and text
longer than its column. Neither may be a 500: null is either allowed or
refused (422), and too-long text is refused before the database sees it
(SQLite keeps it, PostgreSQL fails with "value too long")."""

from __future__ import annotations

import re

import pytest

from arcadarr.main import create_app
from arcadarr.models import (
    Collection,
    CouchDevice,
    CouchProfile,
    LibraryFolder,
    MonitorRule,
    QualityProfile,
    User,
)

TOO_LONG = "x" * 100_001


@pytest.fixture
def client():
    """Answers a server error as a 500 instead of raising it, so each test
    lists every field that fails."""
    from fastapi.testclient import TestClient

    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def _routes() -> list[tuple[str, str, str]]:
    spec = create_app().openapi()
    out = []
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            if method not in ("put", "patch"):
                continue
            content = op.get("requestBody", {}).get("content", {})
            schema = content.get("application/json", {}).get("schema", {})
            if "$ref" in schema:
                out.append((method, path, schema["$ref"].rsplit("/", 1)[-1]))
    return out


ROUTES = _routes()
SCHEMAS = create_app().openapi()["components"]["schemas"]


def _is_text(prop: dict) -> bool:
    kinds = [prop.get("type")] + [a.get("type") for a in prop.get("anyOf", [])]
    return "string" in kinds and "enum" not in prop and not prop.get("format")


@pytest.fixture
def ids(session, sample_game, sample_platform, tmp_path):
    rows = {
        "profile_id": QualityProfile(name="Inputs test"),
        "cid": Collection(slug="c", name="C"),
        "rule_id": MonitorRule(name="r", kind="franchise", value="Zelda"),
        "folder_id": LibraryFolder(name="Second", path=str(tmp_path)),
        "user_id": User(username="someone", username_key="someone"),
        "device_id": CouchDevice(name="TV"),
        "pid": CouchProfile(name="Kid", name_key="kid"),
    }
    session.add_all(rows.values())
    session.commit()
    out = {k: str(v.id) for k, v in rows.items()}
    out["game_id"] = str(sample_game.id)
    out["slug"] = sample_platform.slug
    return out


def _url(path: str, ids: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: ids[m.group(1)], path)


def test_every_patch_and_put_is_covered():
    # A new route gets checked here without anyone adding it by hand.
    assert len(ROUTES) >= 17
    assert ("patch", "/api/games/{game_id}", "GamePatch") in ROUTES


@pytest.mark.parametrize(("method", "path", "model"), ROUTES, ids=[f"{m} {p}" for m, p, _ in ROUTES])
def test_null_in_every_field_is_never_a_server_error(client, ids, method, path, model):
    props = SCHEMAS[model].get("properties", {})
    broken = []
    for field in props:
        r = client.request(method.upper(), _url(path, ids), json={field: None})
        if r.status_code >= 500:
            broken.append(field)
    assert broken == []
    r = client.request(method.upper(), _url(path, ids), json=dict.fromkeys(props))
    assert r.status_code < 500, (r.status_code, r.text[:300])
    r = client.request(method.upper(), _url(path, ids), json=None)
    assert r.status_code < 500, (r.status_code, r.text[:300])


@pytest.mark.parametrize(("method", "path", "model"), ROUTES, ids=[f"{m} {p}" for m, p, _ in ROUTES])
def test_text_longer_than_its_column_is_refused(client, ids, method, path, model):
    props = SCHEMAS[model].get("properties", {})
    kept = []
    for field, prop in props.items():
        if not _is_text(prop):
            continue
        r = client.request(method.upper(), _url(path, ids), json={field: TOO_LONG})
        # The TV's own profile route needs the TV's sign-in first; the admin
        # route beside it takes the same fields and is checked as admin.
        if r.status_code != 422 and not (path.startswith("/api/couch/profiles/") and r.status_code == 401):
            kept.append((field, r.status_code))
    assert kept == []


def test_settings_take_null_and_long_values_without_a_server_error(client):
    from arcadarr.api.settings import WRITABLE_KEYS

    for key in sorted(WRITABLE_KEYS):
        for value in (None, TOO_LONG):
            r = client.put("/api/settings", json={"values": {key: value}})
            assert r.status_code < 500, (key, r.status_code, r.text[:300])
