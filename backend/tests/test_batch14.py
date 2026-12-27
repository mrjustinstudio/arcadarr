"""Security headers, named API keys, release-notes script."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------- security headers ----------


def test_security_headers_present(client):
    res = client.get("/api/games")
    for header in (
        "Content-Security-Policy",
        "X-Content-Type-Options",
        "X-Frame-Options",
        "Referrer-Policy",
        "Permissions-Policy",
    ):
        assert header in res.headers, f"missing {header}"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["X-Content-Type-Options"] == "nosniff"


def test_csp_allows_only_our_own_fonts(client):
    csp = client.get("/api/games").headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "font-src 'self' data:" in csp
    # Fonts ship with Arcadarr: nothing from Google.
    assert "googleapis" not in csp and "gstatic" not in csp


# ---------- named API keys ----------


def test_create_named_key_returns_plaintext_once(client):
    res = client.post("/api/security/api-keys", json={"name": "prowlarr"}).json()
    assert res["name"] == "prowlarr"
    assert "key" in res
    assert len(res["key"]) == 40
    assert res["key_prefix"] == res["key"][:8]


def test_named_key_listed_without_plaintext(client):
    res = client.post("/api/security/api-keys", json={"name": "deluge"}).json()
    assert "key" in res
    listed = client.get("/api/security/api-keys").json()
    row = next(r for r in listed if r["name"] == "deluge")
    assert "key" not in row
    assert row["key_prefix"] == res["key_prefix"]


def test_duplicate_name_400(client):
    client.post("/api/security/api-keys", json={"name": "alpha"})
    res = client.post("/api/security/api-keys", json={"name": "alpha"})
    assert res.status_code == 400


def test_named_key_authenticates_request(client):
    from arcadarr import security

    created = client.post("/api/security/api-keys", json={"name": "bot"}).json()
    security.set_password("correctpassword")
    security.set_auth_required(True)
    res = client.get("/api/games", headers={"X-Api-Key": created["key"]})
    assert res.status_code == 200


def test_revoked_named_key_rejected(client):
    from arcadarr import security

    created = client.post("/api/security/api-keys", json={"name": "stale"}).json()
    client.post(f"/api/security/api-keys/{created['id']}/revoke")
    security.set_password("correctpassword")
    security.set_auth_required(True)
    res = client.get("/api/games", headers={"X-Api-Key": created["key"]})
    assert res.status_code == 401


def test_delete_named_key(client):
    created = client.post("/api/security/api-keys", json={"name": "delete-me"}).json()
    res = client.delete(f"/api/security/api-keys/{created['id']}")
    assert res.status_code == 204
    listed = client.get("/api/security/api-keys").json()
    assert all(r["id"] != created["id"] for r in listed)


def test_named_key_stamps_last_used(client):
    from arcadarr import security
    from arcadarr.db import SessionLocal
    from arcadarr.models import ApiKey

    created = client.post("/api/security/api-keys", json={"name": "track"}).json()
    security.set_password("correctpassword")
    security.set_auth_required(True)
    client.get("/api/games", headers={"X-Api-Key": created["key"]})

    with SessionLocal() as s:
        row = s.get(ApiKey, created["id"])
        assert row.last_used_at is not None


# ---------- release-notes script ----------


def test_release_notes_script_runs():
    script = REPO_ROOT / "scripts" / "release-notes.sh"
    res = subprocess.run(
        ["bash", str(script)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert res.returncode == 0
    assert "What changed" in res.stdout


def test_release_notes_script_includes_compare_link():
    res = subprocess.run(
        ["bash", str(REPO_ROOT / "scripts" / "release-notes.sh")],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert "compare" in res.stdout


# ---------- renovate config ----------


def test_renovate_json_parseable():
    import json

    blob = (REPO_ROOT / "renovate.json").read_text()
    data = json.loads(blob)
    assert "extends" in data
    assert any("github-action" in e or "pinAll" in e for e in data["extends"])
