"""End-to-end auth — login, logout, API key, middleware gating, WS auth."""

from __future__ import annotations

import pytest

from arcadarr import security


# ---------- security helper unit tests ----------


def test_no_password_by_default(client):
    assert security.has_password() is False


def test_set_password_minimum_length(client):
    with pytest.raises(ValueError):
        security.set_password("short")


def test_set_and_verify_password(client):
    security.set_password("correctpassword")
    assert security.has_password() is True
    assert security.verify_password_setting("correctpassword") is True
    assert security.verify_password_setting("wrong") is False


def test_get_or_create_api_key_is_stable(client):
    a = security.get_or_create_api_key()
    b = security.get_or_create_api_key()
    assert a == b
    assert len(a) == 40


def test_rotate_api_key_changes_value(client):
    a = security.get_or_create_api_key()
    b = security.rotate_api_key()
    assert a != b


def test_set_auth_required_refuses_without_password(client):
    with pytest.raises(ValueError):
        security.set_auth_required(True)


def test_set_auth_required_allowed_after_password_set(client):
    security.set_password("correctpassword")
    security.set_auth_required(True)
    assert security.is_auth_required() is True
    security.set_auth_required(False)
    assert security.is_auth_required() is False


def test_reset_auth_state_clears_everything(client):
    security.set_password("correctpassword")
    security.get_or_create_api_key()
    security.set_auth_required(True)
    security.reset_auth_state()
    assert security.has_password() is False
    # Back to a fresh install: sign-in required, first-run account screen.
    assert security.is_auth_required() is True
    assert security.needs_setup() is True


# ---------- /api/security/status ----------


def test_status_default(client):
    body = client.get("/api/security/status").json()
    assert body == {
        "auth_required": False,
        "has_password": False,
        "authenticated": True,  # auth not required → effectively authenticated
        "setup_required": False,
        "local_bypass": False,
        "user": None,
        "name_required": False,
        "reset_for": None,
        "bypass_warning": False,
    }


def test_status_after_password_set(client):
    security.set_password("correctpassword")
    body = client.get("/api/security/status").json()
    assert body["has_password"] is True


# ---------- login + cookie ----------


def test_login_refused_when_no_password(client):
    res = client.post("/api/security/login", json={"password": "x"})
    assert res.status_code == 400


def test_login_with_correct_password_sets_cookie(client):
    security.set_password("correctpassword")
    res = client.post("/api/security/login", json={"password": "correctpassword"})
    assert res.status_code == 200
    assert security.SESSION_COOKIE in res.cookies


def test_login_with_wrong_password_returns_401(client):
    security.set_password("correctpassword")
    res = client.post("/api/security/login", json={"password": "wrong-password"})
    assert res.status_code == 401


def test_logout_clears_cookie(client):
    security.set_password("correctpassword")
    client.post("/api/security/login", json={"password": "correctpassword"})
    res = client.post("/api/security/logout")
    assert res.status_code == 200
    # Starlette TestClient persists cookies across requests; after logout,
    # a status check should reflect no session.


# ---------- password change ----------


def test_first_password_set_via_endpoint(client):
    res = client.post(
        "/api/security/password",
        json={"new_password": "correctpassword"},
    )
    assert res.status_code == 200
    assert security.has_password() is True


def test_password_change_requires_current(client):
    security.set_password("oldpassword")
    res = client.post(
        "/api/security/password",
        json={"new_password": "newpassword"},
    )
    assert res.status_code == 401


def test_password_change_with_correct_current(client):
    security.set_password("oldpassword")
    res = client.post(
        "/api/security/password",
        json={"current_password": "oldpassword", "new_password": "newpassword"},
    )
    assert res.status_code == 200
    assert security.verify_password_setting("newpassword") is True


def test_password_too_short_returns_400(client):
    res = client.post("/api/security/password", json={"new_password": "x"})
    assert res.status_code == 422  # pydantic min_length validation


# ---------- API key endpoints ----------


def test_get_api_key_open_mode_needs_signin(client):
    # Sign-in off doesn't hand the key to whoever asks.
    assert client.get("/api/security/api-key").status_code == 401
    security.set_password("correctpassword")
    client.post("/api/security/login", json={"password": "correctpassword"})
    body = client.get("/api/security/api-key").json()
    assert len(body["api_key"]) == 40


def test_rotate_api_key(client):
    security.set_password("correctpassword")
    client.post("/api/security/login", json={"password": "correctpassword"})
    a = client.get("/api/security/api-key").json()["api_key"]
    b = client.post("/api/security/api-key/rotate").json()["api_key"]
    assert a != b


# ---------- auth-required toggle ----------


def test_enable_auth_required_without_password_400(client):
    res = client.put("/api/security/auth-required", json={"enabled": True})
    assert res.status_code == 400


def test_enable_auth_required_after_password_set(client):
    security.set_password("correctpassword")
    res = client.put("/api/security/auth-required", json={"enabled": True})
    assert res.status_code == 200
    assert res.json()["auth_required"] is True


# ---------- middleware gating ----------


def test_open_mode_routes_unauthenticated(client):
    """No auth → /api/games is reachable without credentials."""
    assert client.get("/api/games").status_code == 200


def test_closed_mode_routes_blocked(client):
    security.set_password("correctpassword")
    security.set_auth_required(True)
    res = client.get("/api/games")
    assert res.status_code == 401
    assert "WWW-Authenticate" in res.headers


def test_closed_mode_health_still_open(client):
    security.set_password("correctpassword")
    security.set_auth_required(True)
    res = client.get("/api/system/health")
    assert res.status_code == 200


def test_closed_mode_login_still_open(client):
    security.set_password("correctpassword")
    security.set_auth_required(True)
    res = client.post("/api/security/login", json={"password": "correctpassword"})
    assert res.status_code == 200


def test_closed_mode_status_still_open(client):
    security.set_password("correctpassword")
    security.set_auth_required(True)
    res = client.get("/api/security/status")
    assert res.status_code == 200
    assert res.json()["authenticated"] is False


def test_closed_mode_session_cookie_lets_through(client):
    security.set_password("correctpassword")
    security.set_auth_required(True)
    client.post("/api/security/login", json={"password": "correctpassword"})
    res = client.get("/api/games")
    assert res.status_code == 200


def test_closed_mode_api_key_lets_through(client):
    security.set_password("correctpassword")
    api_key = security.get_or_create_api_key()
    security.set_auth_required(True)
    res = client.get("/api/games", headers={"X-Api-Key": api_key})
    assert res.status_code == 200


def test_closed_mode_api_key_query_param_works(client):
    security.set_password("correctpassword")
    api_key = security.get_or_create_api_key()
    security.set_auth_required(True)
    res = client.get(f"/api/games?api_key={api_key}")
    assert res.status_code == 200


def test_closed_mode_wrong_api_key_blocked(client):
    security.set_password("correctpassword")
    security.set_auth_required(True)
    res = client.get("/api/games", headers={"X-Api-Key": "0" * 40})
    assert res.status_code == 401


# ---------- websocket gating ----------


def test_ws_open_mode_connects(client):
    with client.websocket_connect("/ws/events") as ws:
        from arcadarr.services import events as events_bus

        import time

        time.sleep(0.05)
        events_bus.bus.publish("smoke", {"k": 1})
        msg = ws.receive_json()
        assert msg["event"] == "smoke"


def test_ws_closed_mode_rejects_unauthenticated(client):
    from starlette.websockets import WebSocketDisconnect

    security.set_password("correctpassword")
    security.set_auth_required(True)

    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/ws/events"):
            pass
    assert exc.value.code == 1008


def test_ws_closed_mode_accepts_api_key(client):
    security.set_password("correctpassword")
    api_key = security.get_or_create_api_key()
    security.set_auth_required(True)

    with client.websocket_connect(f"/ws/events?api_key={api_key}") as ws:
        from arcadarr.services import events as events_bus

        import time

        time.sleep(0.05)
        events_bus.bus.publish("smoke", {"k": 2})
        msg = ws.receive_json()
        assert msg["event"] == "smoke"


# ---------- wrong-password limit and HTTPS cookie ----------


def test_login_locks_after_five_wrong_passwords(client):
    security.set_password("correctpassword")
    for _ in range(5):
        assert client.post("/api/security/login", json={"password": "nope-nope"}).status_code == 401
    # Locked now: even the right password is refused until the lockout ends.
    res = client.post("/api/security/login", json={"password": "correctpassword"})
    assert res.status_code == 429
    assert int(res.headers["Retry-After"]) > 0
    assert "Try again in 15 minutes" in res.json()["detail"]


def test_correct_password_resets_the_count(client):
    security.set_password("correctpassword")
    for _ in range(4):
        client.post("/api/security/login", json={"password": "nope-nope"})
    assert client.post("/api/security/login", json={"password": "correctpassword"}).status_code == 200
    for _ in range(4):
        assert client.post("/api/security/login", json={"password": "nope-nope"}).status_code == 401
    assert client.post("/api/security/login", json={"password": "correctpassword"}).status_code == 200


def test_wrong_current_password_counts_too(client):
    security.set_password("correctpassword")
    for _ in range(5):
        res = client.post(
            "/api/security/password",
            json={"current_password": "nope-nope", "new_password": "anotherpassword"},
        )
        assert res.status_code == 401
    assert client.post("/api/security/login", json={"password": "correctpassword"}).status_code == 429


def test_throttle_per_client_total_and_expiry():
    from arcadarr.login_throttle import LoginThrottle

    now = [1000.0]
    t = LoginThrottle(max_per_client=3, max_total=5, window=60, lockout=120, clock=lambda: now[0])
    for _ in range(3):
        t.failed("a")
    assert t.retry_after("a") == 120
    assert t.retry_after("b") == 0
    # Two more from other addresses reach the overall limit: everyone waits.
    t.failed("b")
    t.failed("c")
    assert t.retry_after("d") == 120
    now[0] += 121
    assert t.retry_after("a") == 0 and t.retry_after("d") == 0
    # Failures older than the window don't add up.
    t.failed("e")
    t.failed("e")
    now[0] += 61
    t.failed("e")
    assert t.retry_after("e") == 0


def test_session_cookie_secure_only_over_https():
    from fastapi.testclient import TestClient

    from arcadarr.main import create_app

    security.set_password("correctpassword")
    app = create_app()
    with TestClient(app, base_url="http://testserver") as plain:
        res = plain.post("/api/security/login", json={"password": "correctpassword"})
        assert "secure" not in res.headers["set-cookie"].lower()
    with TestClient(app, base_url="https://testserver") as tls:
        res = tls.post("/api/security/login", json={"password": "correctpassword"})
        assert "secure" in res.headers["set-cookie"].lower()


# ---------- signed-out page loads ----------


def test_signed_out_page_gets_the_web_app_and_api_stays_closed(client, tmp_path, monkeypatch):
    """Opening /games while signed out serves the web app (which shows
    sign-in), not a raw 401. The API, /metrics and non-GET calls stay closed."""
    from fastapi.testclient import TestClient

    from arcadarr import main

    (tmp_path / "index.html").write_text('<div id="root"></div>', encoding="utf-8")
    monkeypatch.setattr(main, "STATIC_DIR", tmp_path)
    security.set_password("correctpassword")
    security.set_auth_required(True)
    with TestClient(main.create_app()) as c:
        for page in ("/games", "/settings/general", "/collections/3"):
            res = c.get(page)
            assert res.status_code == 200, page
            assert '<div id="root">' in res.text
        assert c.get("/api/games").status_code == 401
        assert c.get("/api").status_code == 401
        assert c.get("/metrics").status_code == 401
        assert c.post("/games").status_code == 401
