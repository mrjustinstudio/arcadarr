"""Linking a TV to RetroCouch with a code (api/couch_link.py), linked-TV
keys, and the RetroCouch web page's profile and save tools."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from arcadarr import security
from arcadarr.api import couch_link
from arcadarr.config import settings
from arcadarr.models import CouchDevice, CouchLink, Edition, Game, Platform, _utcnow
from arcadarr.services import api_keys

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setenv("ARCADARR_DISABLE_RATE_LIMIT", "1")
    monkeypatch.setattr(couch_link, "MIN_POLL_GAP", 0.0)
    couch_link.reset_limits()
    yield
    couch_link.reset_limits()


def _auth_on():
    security.set_password("correct horse battery")
    security.set_auth_required(True)


def _admin_key() -> dict:
    return {"X-Api-Key": api_keys.create_key("admin-test")["key"]}


def _start(client, name="Living room TV"):
    r = client.post("/api/couch/link/start", json={"device_name": name, "platform": "tvos"})
    assert r.status_code == 200, r.text
    return r.json()


def _poll(client, link):
    return client.post(
        "/api/couch/link/poll", json={"link_id": link["link_id"], "poll_secret": link["poll_secret"]}
    )


def _link_tv(client, name="Living room TV", headers=None) -> tuple[str, int]:
    """Start, approve and pick up a key. Returns (key, device_id)."""
    link = _start(client, name)
    r = client.post("/api/couch/link/approve", json={"code": link["code"]}, headers=headers or {})
    assert r.status_code == 200, r.text
    body = _poll(client, link).json()
    return body["api_key"], body["device_id"]


def _game(session, slug="nes", title="Zelda") -> Game:
    p = session.scalar(select(Platform).where(Platform.slug == slug))
    g = Game(title=title, slug=title.lower(), platform_id=p.id)
    session.add(g)
    session.flush()
    path = settings.library_dir / slug / f"{title}.nes"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"ROM")
    session.add(Edition(game_id=g.id, file_path=str(path), file_size=3))
    session.commit()
    return g


# ---------- codes ----------


def test_start_shape(client):
    link = _start(client)
    assert set(link) == {"link_id", "code", "poll_secret", "expires_in", "interval", "link_path"}
    assert re.fullmatch(r"[A-HJKMNP-Z2-9]{3}-[A-HJKMNP-Z2-9]{3}", link["code"])
    assert link["expires_in"] == 600 and link["interval"] == 3
    assert link["link_path"] == f"/couch/link?code={link['code']}"
    from arcadarr.db import SessionLocal

    with SessionLocal() as s:
        stored = s.get(CouchLink, link["link_id"])
        assert stored.poll_secret_hash != link["poll_secret"]
        assert link["poll_secret"] not in stored.poll_secret_hash
        assert stored.code == link["code"].replace("-", "")


def test_code_alphabet_has_no_lookalikes():
    for c in "0O1IL":
        assert c not in couch_link.ALPHABET
    assert len(couch_link.ALPHABET) == 31


def test_normalize_code():
    assert couch_link.normalize_code("abc-def") == "ABCDEF"
    assert couch_link.normalize_code("ABCDEF") == "ABCDEF"
    assert couch_link.normalize_code(" xyz 234 ") == "XYZ234"
    assert couch_link.normalize_code("ABC-DE0") is None  # 0 isn't used
    assert couch_link.normalize_code("ABCDE") is None
    assert couch_link.normalize_code("") is None


def test_start_validates_name(client):
    assert client.post("/api/couch/link/start", json={"device_name": "  "}).status_code == 422
    assert client.post("/api/couch/link/start", json={"device_name": "x" * 61}).status_code == 422
    assert (
        client.post("/api/couch/link/start", json={"device_name": "TV", "platform": "Bad!"}).status_code
        == 422
    )
    assert client.post("/api/couch/link/start", json={"device_name": "TV"}).status_code == 200


# ---------- the happy path ----------


def test_start_poll_approve_happy_path(client, session):
    link = _start(client)
    r = _poll(client, link)
    assert r.status_code == 202 and r.json() == {"status": "pending"}

    pending = client.get("/api/couch/link/pending").json()
    assert len(pending) == 1
    assert pending[0]["code"] == link["code"]
    assert pending[0]["device_name"] == "Living room TV"
    assert pending[0]["client_ip"] == "testclient"
    assert 0 < pending[0]["expires_in"] <= 600

    # Lower case and no dash is fine; the name can be changed on the way.
    code = link["code"].replace("-", "").lower()
    r = client.post("/api/couch/link/approve", json={"code": code, "device_name": "Den TV"})
    assert r.status_code == 200
    assert r.json()["device"]["name"] == "Den TV"
    assert r.json()["device"]["linked"] is False
    assert client.get("/api/couch/link/pending").json() == []

    r = _poll(client, link)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "approved"
    assert body["server_name"] == "Arcadarr"
    assert isinstance(body["device_id"], int)
    key = body["api_key"]
    assert len(key) >= 32

    # Only a hash is stored.
    row = session.get(CouchDevice, body["device_id"])
    session.refresh(row)
    assert row.key_hash and key not in row.key_hash

    # The key is handed over once.
    r = _poll(client, link)
    assert r.status_code == 410 and r.json() == {"status": "expired"}

    # And it works on the couch API.
    assert client.get("/api/couch/systems", headers={"X-Api-Key": key}).status_code == 200
    devices = client.get("/api/couch/devices").json()
    assert [(d["name"], d["linked"]) for d in devices] == [("Den TV", True)]
    assert devices[0]["last_seen_at"] is not None


def test_server_name_in_poll_and_health(client):
    assert client.get("/api/couch/admin/settings").json() == {"server_name": "Arcadarr"}
    r = client.put("/api/couch/admin/settings", json={"server_name": "Living Room"})
    assert r.json() == {"server_name": "Living Room"}
    assert client.put("/api/couch/admin/settings", json={"server_name": " "}).status_code == 422
    health = client.get("/api/system/health").json()
    assert health["app"] == "arcadarr"
    assert health["couch"] is True
    assert health["server_name"] == "Living Room"
    link = _start(client)
    client.post("/api/couch/link/approve", json={"code": link["code"]})
    assert _poll(client, link).json()["server_name"] == "Living Room"


def test_health_is_open_with_sign_in_on(client):
    _auth_on()
    r = client.get("/api/system/health")
    assert r.status_code == 200 and r.json()["app"] == "arcadarr"


# ---------- expiry, deny, bad codes ----------


def _expire(session, link_id: str) -> None:
    row = session.get(CouchLink, link_id)
    row.expires_at = _utcnow() - timedelta(seconds=1)
    session.commit()


def test_expired_code(client, session):
    link = _start(client)
    _expire(session, link["link_id"])
    r = _poll(client, link)
    assert r.status_code == 410 and r.json() == {"status": "expired"}
    assert client.post("/api/couch/link/approve", json={"code": link["code"]}).status_code == 404
    assert client.get("/api/couch/link/pending").json() == []


def test_approved_but_never_picked_up(client, session):
    link = _start(client)
    dev_id = client.post("/api/couch/link/approve", json={"code": link["code"]}).json()["device"]["id"]
    _expire(session, link["link_id"])
    r = _poll(client, link)
    assert r.status_code == 410 and r.json() == {"status": "expired"}
    session.expire_all()
    assert session.get(CouchDevice, dev_id) is None


def test_deny(client):
    link = _start(client)
    assert client.post("/api/couch/link/deny", json={"code": link["code"]}).json() == {"ok": True}
    r = _poll(client, link)
    assert r.status_code == 410 and r.json() == {"status": "denied"}
    assert client.post("/api/couch/link/approve", json={"code": link["code"]}).status_code == 404
    assert client.get("/api/couch/devices").json() == []


def test_unlinked_before_pickup_is_denied(client):
    link = _start(client)
    dev = client.post("/api/couch/link/approve", json={"code": link["code"]}).json()["device"]
    assert client.delete(f"/api/couch/devices/{dev['id']}").status_code == 204
    r = _poll(client, link)
    assert r.status_code == 410 and r.json() == {"status": "denied"}


def test_bad_code(client):
    _start(client)
    assert client.post("/api/couch/link/approve", json={"code": "ZZZ-ZZZ"}).status_code == 404
    assert client.post("/api/couch/link/approve", json={"code": "nope"}).status_code == 404
    assert client.post("/api/couch/link/deny", json={"code": "ZZZ-ZZZ"}).status_code == 404


def test_wrong_codes_are_rate_limited(client):
    link = _start(client)
    good = link["code"]
    bad = "ZZZ-ZZZ" if good != "ZZZ-ZZZ" else "YYY-YYY"
    for _ in range(couch_link.BAD_CODES_PER_IP):
        assert client.post("/api/couch/link/approve", json={"code": bad}).status_code == 404
    r = client.post("/api/couch/link/approve", json={"code": good})
    assert r.status_code == 429
    assert "Retry-After" in r.headers


def test_poll_wrong_secret_and_unknown_link(client):
    link = _start(client)
    r = client.post("/api/couch/link/poll", json={"link_id": link["link_id"], "poll_secret": "wrong"})
    assert r.status_code == 404
    r = client.post("/api/couch/link/poll", json={"link_id": "nope", "poll_secret": link["poll_secret"]})
    assert r.status_code == 404
    assert _poll(client, link).status_code == 202


def test_bad_polls_are_rate_limited(client):
    link = _start(client)
    for _ in range(couch_link.BAD_POLLS_PER_IP):
        client.post("/api/couch/link/poll", json={"link_id": "nope", "poll_secret": "x"})
    assert _poll(client, link).status_code == 429


def test_polling_too_fast(client, monkeypatch):
    monkeypatch.setattr(couch_link, "MIN_POLL_GAP", 60.0)
    link = _start(client)
    assert _poll(client, link).status_code == 202
    assert _poll(client, link).status_code == 429


def test_starts_are_rate_limited_per_address(client):
    for _ in range(couch_link.STARTS_PER_IP):
        _start(client)
    r = client.post("/api/couch/link/start", json={"device_name": "TV"})
    assert r.status_code == 429
    assert "Retry-After" in r.headers


def test_pending_links_are_capped(client, monkeypatch):
    monkeypatch.setattr(couch_link, "MAX_PENDING", 3)
    for _ in range(3):
        _start(client)
    assert client.post("/api/couch/link/start", json={"device_name": "TV"}).status_code == 429


def test_old_links_are_purged(client, session):
    link = _start(client)
    row = session.get(CouchLink, link["link_id"])
    row.expires_at = _utcnow() - timedelta(hours=2)
    session.commit()
    _start(client)
    session.expire_all()
    assert session.get(CouchLink, link["link_id"]) is None


# ---------- what a TV's key can reach ----------


def test_device_key_is_couch_only(client):
    _auth_on()
    admin = _admin_key()
    key, dev_id = _link_tv(client, headers=admin)
    tv = {"X-Api-Key": key}
    assert client.get("/api/couch/systems", headers=tv).status_code == 200
    assert client.get("/api/couch/profiles", headers=tv).status_code == 200
    assert client.get("/api/couch/systems", params={"api_key": key}).status_code == 200
    # Nothing outside the couch API ...
    for path in ("/api/games", "/api/platforms", "/api/security/api-keys", "/api/security/api-key"):
        assert client.get(path, headers=tv).status_code == 401, path
    assert client.get("/api/games", params={"api_key": key}).status_code == 401
    # ... and none of the couch admin tools.
    for method, path in (
        ("get", "/api/couch/link/pending"),
        ("post", "/api/couch/link/approve"),
        ("get", "/api/couch/devices"),
        ("delete", f"/api/couch/devices/{dev_id}"),
        ("get", "/api/couch/admin/profiles"),
        ("get", "/api/couch/admin/settings"),
    ):
        assert client.request(method, path, headers=tv).status_code == 401, path
    # The admin key still reaches them.
    assert client.get("/api/couch/devices", headers=admin).status_code == 200


def test_device_key_works_with_sign_in_off(client):
    key, _ = _link_tv(client)
    assert client.get("/api/couch/systems", headers={"X-Api-Key": key}).status_code == 200
    assert client.get("/api/couch/systems").status_code == 401  # still needs a key
    wrong = key[:-1] + ("1" if key[-1] != "1" else "2")
    assert client.get("/api/couch/systems", headers={"X-Api-Key": wrong}).status_code == 401


def test_unlink_revokes_at_once(client):
    key, dev_id = _link_tv(client)
    tv = {"X-Api-Key": key}
    assert client.get("/api/couch/systems", headers=tv).status_code == 200
    assert client.delete(f"/api/couch/devices/{dev_id}").status_code == 204
    assert client.get("/api/couch/systems", headers=tv).status_code == 401
    assert client.delete(f"/api/couch/devices/{dev_id}").status_code == 404


def test_rename_device(client):
    _, dev_id = _link_tv(client)
    r = client.patch(f"/api/couch/devices/{dev_id}", json={"name": "Bedroom TV"})
    assert r.status_code == 200 and r.json()["name"] == "Bedroom TV"
    assert client.patch(f"/api/couch/devices/{dev_id}", json={"name": ""}).status_code == 422
    assert client.patch("/api/couch/devices/999", json={"name": "x"}).status_code == 404


def test_named_keys_still_work_on_couch(client):
    named = api_keys.create_key("old-testflight")["key"]
    assert client.get("/api/couch/systems", headers={"X-Api-Key": named}).status_code == 200
    _auth_on()
    assert client.get("/api/couch/systems", headers={"X-Api-Key": named}).status_code == 200
    assert client.get("/api/couch/systems").status_code == 401


# ---------- admin rules ----------

ADMIN_ROUTES = [
    ("get", "/api/couch/link/pending"),
    ("post", "/api/couch/link/approve"),
    ("post", "/api/couch/link/deny"),
    ("get", "/api/couch/devices"),
    ("patch", "/api/couch/devices/1"),
    ("delete", "/api/couch/devices/1"),
    ("get", "/api/couch/admin/settings"),
    ("put", "/api/couch/admin/settings"),
    ("get", "/api/couch/admin/profiles"),
    ("post", "/api/couch/admin/profiles"),
    ("patch", "/api/couch/admin/profiles/1"),
    ("delete", "/api/couch/admin/profiles/1"),
    ("get", "/api/couch/admin/profiles/1/saves"),
    ("get", "/api/couch/admin/profiles/1/games/1/saves/sram/0/screenshot"),
    ("delete", "/api/couch/admin/profiles/1/games/1/saves/sram/0"),
]


def test_admin_routes_listed_cover_the_router():
    def shape(path: str) -> str:
        return re.sub(r"/(?:\{[^}]+\}|[0-9]+|sram)(?=/|$)", "/X", path)

    listed = {(m.upper(), shape(p)) for m, p in ADMIN_ROUTES}
    routed = {(m, shape(r.path)) for r in couch_link.admin_router.routes for m in r.methods}
    assert routed == listed


def test_admin_routes_need_sign_in_when_it_is_on(client):
    _auth_on()
    for method, path in ADMIN_ROUTES:
        assert client.request(method, path).status_code == 401, (method, path)


def test_every_couch_route_has_auth(client):
    """With sign-in on, the middleware lets every /api/couch path through to
    the routes for TV keys, so each route must check for itself."""
    _auth_on()
    from fastapi.routing import APIRoute

    open_paths = {"/api/couch/link/start", "/api/couch/link/poll"}
    checked = 0
    from arcadarr.api import couch

    routes = [*couch.router.routes, *couch_link.link_router.routes, *couch_link.admin_router.routes]
    for route in routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api/couch"):
            continue
        if route.path in open_paths:
            continue
        path = re.sub(r"\{[^}]+\}", "1", route.path).replace("/saves/1/1", "/saves/sram/0")
        for method in route.methods:
            r = client.request(method, path, headers={"X-Api-Key": "a-made-up-key-0123456789"})
            assert r.status_code == 401, (method, path, r.status_code)
            checked += 1
    assert checked > 30


def test_session_cookie_is_admin(client):
    _auth_on()
    client.cookies.set(security.SESSION_COOKIE, security.issue_session_cookie())
    link = _start(client)
    assert client.get("/api/couch/link/pending").status_code == 200
    assert client.post("/api/couch/link/approve", json={"code": link["code"]}).status_code == 200


def test_link_start_and_poll_are_open_with_sign_in_on(client):
    _auth_on()
    link = _start(client)
    assert _poll(client, link).status_code == 202


# ---------- profiles and saves on the web page ----------


def test_admin_profiles_and_pins(client):
    r = client.post("/api/couch/admin/profiles", json={"name": "Alex", "color": "#3366FF", "pin": "1234"})
    assert r.status_code == 201
    pid = r.json()["id"]
    assert r.json()["has_pin"] is True
    profiles = client.get("/api/couch/admin/profiles").json()
    assert profiles[0]["name"] == "Alex" and profiles[0]["save_count"] == 0
    r = client.patch(f"/api/couch/admin/profiles/{pid}", json={"name": "Jay", "pin": None})
    assert r.json()["name"] == "Jay" and r.json()["has_pin"] is False
    assert client.post("/api/couch/admin/profiles", json={"name": "jay"}).status_code == 409
    assert client.delete(f"/api/couch/admin/profiles/{pid}").status_code == 204
    assert client.get("/api/couch/admin/profiles").json() == []


def test_admin_saves(client, session):
    g = _game(session)
    key, _ = _link_tv(client)
    tv = {"X-Api-Key": key}
    pid = client.post("/api/couch/profiles", json={"name": "Kid"}, headers=tv).json()["id"]
    base = f"/api/couch/profiles/{pid}/games/{g.id}/saves"
    assert client.put(f"{base}/sram/0", content=b"SRAM", headers=tv).status_code == 200
    import base64

    shot = {**tv, "X-Screenshot": base64.b64encode(PNG).decode()}
    assert client.put(f"{base}/state/1", content=b"STATE", headers=shot).status_code == 200

    saves = client.get(f"/api/couch/admin/profiles/{pid}/saves").json()
    assert {(s["kind"], s["slot"]) for s in saves} == {("sram", 0), ("state", 1)}
    state = next(s for s in saves if s["kind"] == "state")
    assert state["game_title"] == "Zelda" and state["system"] == "nes"
    assert state["screenshot"].startswith(f"/api/couch/admin/profiles/{pid}/")
    r = client.get(state["screenshot"])
    assert r.status_code == 200 and r.content == PNG
    assert client.get("/api/couch/admin/profiles").json()[0]["save_count"] == 2

    r = client.delete(f"/api/couch/admin/profiles/{pid}/games/{g.id}/saves/state/1")
    assert r.status_code == 204
    assert len(client.get(f"/api/couch/admin/profiles/{pid}/saves").json()) == 1
    assert client.get(f"{base}/state/1", headers=tv).status_code == 404
    assert client.get("/api/couch/admin/profiles/999/saves").status_code == 404
