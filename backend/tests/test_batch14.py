"""Security headers, named API keys, the Renovate config."""

from __future__ import annotations

from pathlib import Path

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


def test_no_inline_styles_or_scripts_and_kept_apart_from_other_sites(client):
    res = client.get("/api/games")
    csp = res.headers["Content-Security-Policy"]
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert "style-src 'self';" in csp and "script-src 'self';" in csp
    assert "object-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert res.headers["Cross-Origin-Opener-Policy"] == "same-origin"
    assert res.headers["Cross-Origin-Embedder-Policy"] == "require-corp"
    # Pictures only from here: outside covers come through /api/covers.
    assert "img-src 'self' data: blob:;" in csp and "https:" not in csp and "http:" not in csp
    # No source a whole scheme wide (ZAP 10055): the WebSocket is this site's own.
    assert "connect-src 'self';" in csp and "ws:" not in csp and "wss:" not in csp
    assert res.headers["Cross-Origin-Resource-Policy"] == "same-origin"
    policy = res.headers["Permissions-Policy"]
    for off in ("camera=()", "microphone=()", "geolocation=()", "payment=()", "usb=()"):
        assert off in policy
    # The only two the website uses, and only for itself.
    assert "clipboard-write=(self)" in policy and "fullscreen=(self)" in policy


def test_the_website_sets_no_style_a_strict_csp_would_block():
    """React's style={{...}} goes through the DOM, which a CSP allows; a <style>
    element, a style="..." string or setAttribute('style') would be blocked."""
    src = REPO_ROOT / "frontend" / "src"
    files = [*src.rglob("*.jsx"), *src.rglob("*.js"), REPO_ROOT / "frontend" / "index.html"]
    found = [
        f"{f.relative_to(REPO_ROOT)}: {bad}"
        for f in files
        if "__tests__" not in f.parts and not f.name.endswith((".test.js", ".test.jsx"))
        for bad in (
            "<style",
            'style="',
            "setAttribute('style'",
            'setAttribute("style"',
            "dangerouslySetInnerHTML",
        )
        if bad in f.read_text(encoding="utf-8")
    ]
    assert not found, found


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


# ---------- renovate config ----------


def test_renovate_json_parseable():
    import json

    blob = (REPO_ROOT / "renovate.json").read_text()
    data = json.loads(blob)
    assert "extends" in data
    assert any("github-action" in e or "pinAll" in e for e in data["extends"])
