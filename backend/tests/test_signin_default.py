"""Sign-in on by default: the first-run admin account, the local-address
opt-out, API docs behind sign-in, the API key only for signed-in callers,
and sign-in staying on over restarts."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arcadarr import runtime_config, security


@pytest.fixture
def fresh(isolated_data_dir):
    """A fresh install: the sign-in switch was never set."""
    runtime_config.delete(security.AUTH_REQUIRED_KEY)
    from arcadarr.main import create_app

    with TestClient(create_app()) as c:
        yield c


def _client_from(host: str):
    from arcadarr.main import create_app

    return TestClient(create_app(), client=(host, 50000))


# ---------- a fresh install ----------


def test_fresh_install_requires_signin(fresh):
    assert security.is_auth_required() is True
    body = fresh.get("/api/security/status").json()
    assert body["auth_required"] is True
    assert body["has_password"] is False
    assert body["authenticated"] is False
    assert body["setup_required"] is True
    assert body["local_bypass"] is False


@pytest.mark.parametrize(
    "path",
    ["/api/games", "/api/settings", "/api/security/api-key", "/metrics", "/api/system/library-dir"],
)
def test_nothing_works_before_the_admin_account(fresh, path):
    res = fresh.get(path)
    assert res.status_code == 401
    assert res.json().get("setup_required") is True


def test_signin_cant_be_turned_off_before_the_account(fresh):
    res = fresh.put("/api/security/auth-required", json={"enabled": False})
    assert res.status_code == 401
    assert security.is_auth_required() is True


def test_health_and_the_web_app_stay_reachable(fresh):
    assert fresh.get("/api/system/health").status_code == 200
    assert fresh.get("/api/security/status").status_code == 200


def test_open_health_shows_only_the_overall_result(fresh):
    body = fresh.get("/api/system/health").json()
    assert set(body) == {"status", "version", "app", "couch", "server_name", "instance", "database"}
    assert "checks" not in body


def test_signed_in_health_shows_the_checks(fresh):
    fresh.post("/api/security/password", json={"new_password": "correct horse"})
    body = fresh.get("/api/system/health").json()
    assert {"db_write", "library", "disk_space"} <= set(body["checks"])


def test_creating_the_admin_account_signs_in(fresh):
    res = fresh.post("/api/security/password", json={"new_password": "correct horse"})
    assert res.status_code == 200
    assert security.SESSION_COOKIE in res.cookies
    body = fresh.get("/api/security/status").json()
    assert body["setup_required"] is False
    assert body["authenticated"] is True
    assert fresh.get("/api/games").status_code == 200


def test_second_account_creation_needs_the_current_password(fresh):
    fresh.post("/api/security/password", json={"new_password": "correct horse"})
    fresh.cookies.clear()
    res = fresh.post("/api/security/password", json={"new_password": "takeover!!"})
    assert res.status_code == 401
    assert security.verify_password_setting("correct horse") is True


def test_after_setup_a_stranger_gets_401(fresh):
    fresh.post("/api/security/password", json={"new_password": "correct horse"})
    fresh.cookies.clear()
    assert fresh.get("/api/games").status_code == 401
    assert fresh.get("/api/security/api-key").status_code == 401


def test_reset_auth_goes_back_to_first_run(fresh):
    fresh.post("/api/security/password", json={"new_password": "correct horse"})
    security.reset_auth_state()
    assert security.needs_setup() is True


# ---------- API docs ----------


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_need_signin(fresh, path):
    fresh.post("/api/security/password", json={"new_password": "correct horse"})
    assert fresh.get(path).status_code == 200
    fresh.cookies.clear()
    assert fresh.get(path).status_code == 401


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_need_signin_during_setup(fresh, path):
    assert fresh.get(path).status_code == 401


# ---------- the API key ----------


def test_api_key_not_given_out_when_signin_is_off(client):
    # Sign-in off (an install from before 0.11) and no password: nobody is
    # signed in, so the key stays hidden.
    assert security.is_auth_required() is False
    res = client.get("/api/security/api-key")
    assert res.status_code == 401
    assert client.post("/api/security/api-key/rotate").status_code == 401


def test_api_key_given_to_a_signed_in_caller_when_signin_is_off(client):
    security.set_password("correct horse")
    client.post("/api/security/login", json={"password": "correct horse"})
    res = client.get("/api/security/api-key")
    assert res.status_code == 200
    assert len(res.json()["api_key"]) == 40


def test_api_key_works_as_identity(client):
    key = security.get_or_create_api_key()
    res = client.get("/api/security/api-key", headers={"X-Api-Key": key})
    assert res.status_code == 200


def test_no_secret_in_the_signed_out_page(fresh):
    key = security.get_or_create_api_key()
    page = fresh.get("/")
    assert key not in page.text


# ---------- the local-address opt-out ----------


def test_is_local_address():
    for host in (
        "127.0.0.1",
        "::1",
        "192.168.1.10",
        "10.0.0.5",
        "172.17.0.1",
        "fd00::1",
        "::ffff:192.168.1.2",
    ):
        assert security.is_local_address(host), host
    for host in ("8.8.8.8", "2001:4860::8888", "203.0.113.9", "100.64.0.1", "testclient", None, ""):
        assert not security.is_local_address(host), host


def test_local_bypass_off_by_default(isolated_data_dir):
    security.set_password("correct horse")
    security.set_auth_required(True)
    with _client_from("192.168.1.10") as c:
        assert c.get("/api/games").status_code == 401


def test_local_bypass_lets_local_addresses_in(isolated_data_dir):
    security.set_password("correct horse")
    security.set_auth_required(True)
    security.set_local_bypass(True)
    with _client_from("192.168.1.10") as c:
        assert c.get("/api/games").status_code == 200
        assert c.get("/api/security/status").json()["authenticated"] is True
    with _client_from("203.0.113.9") as c:
        assert c.get("/api/games").status_code == 401


def test_local_bypass_needs_an_account(client):
    res = client.put("/api/security/local-bypass", json={"enabled": True})
    assert res.status_code == 400
    assert security.is_local_bypass() is False


def test_local_bypass_does_nothing_during_setup(isolated_data_dir):
    runtime_config.delete(security.AUTH_REQUIRED_KEY)
    runtime_config.set_value(security.LOCAL_BYPASS_KEY, "true")
    with _client_from("127.0.0.1") as c:
        assert c.get("/api/games").status_code == 401


# ---------- sign-in stays on over restarts ----------


def _start():
    from arcadarr.main import create_app

    return TestClient(create_app())


def _new_install():
    """As a new install looks: nothing stored about sign-in."""
    runtime_config.delete(security.AUTH_REQUIRED_KEY)
    runtime_config.delete(security.SIGN_IN_BACK_ON_KEY)


def test_set_up_then_restart_still_needs_signin(isolated_data_dir):
    _new_install()
    with _start() as c:
        assert c.get("/api/games").status_code == 401
        assert c.post("/api/security/password", json={"new_password": "correct horse"}).status_code == 200
    assert runtime_config.get_with_fallback(security.AUTH_REQUIRED_KEY) == "true"
    with _start() as c:  # the restart
        assert c.get("/api/games").status_code == 401
        assert c.get("/api/security/status").json()["auth_required"] is True


def test_restart_before_setup_still_needs_signin(isolated_data_dir, session, sample_platform):
    from arcadarr.models import Game

    _new_install()
    session.add(Game(title="Existing", slug="existing", platform_id=sample_platform.id))
    session.commit()
    with _start():
        pass
    with _start() as c:
        assert c.get("/api/games").status_code == 401
        assert c.get("/api/security/status").json()["setup_required"] is True


def test_off_saved_by_0_11_0_is_turned_back_on(isolated_data_dir):
    security.set_password("correct horse")
    runtime_config.set_value(security.AUTH_REQUIRED_KEY, "false")  # what 0.11.0 stored
    runtime_config.delete(security.SIGN_IN_BACK_ON_KEY)
    with _start() as c:  # the first start after the update
        assert c.get("/api/games").status_code == 401
        status = c.get("/api/security/status").json()
        assert status["auth_required"] is True and status["setup_required"] is False


def test_off_without_an_account_gets_the_first_run_page(isolated_data_dir):
    runtime_config.set_value(security.AUTH_REQUIRED_KEY, "false")
    runtime_config.delete(security.SIGN_IN_BACK_ON_KEY)
    with _start() as c:
        assert c.get("/api/games").status_code == 401
        assert c.get("/api/security/status").json()["setup_required"] is True


def test_turned_off_on_purpose_after_the_update_stays_off(isolated_data_dir):
    security.set_password("correct horse")
    runtime_config.delete(security.SIGN_IN_BACK_ON_KEY)
    with _start():
        pass  # the update's first start
    security.set_auth_required(False)  # the owner chooses off
    with _start() as c:
        assert c.get("/api/games").status_code == 200
    with _start() as c:
        assert c.get("/api/games").status_code == 200


def test_on_stays_on_and_the_marker_is_set_once(isolated_data_dir):
    security.set_password("correct horse")
    security.set_auth_required(True)
    runtime_config.delete(security.SIGN_IN_BACK_ON_KEY)
    assert security.turn_sign_in_back_on_once() is False
    assert runtime_config.get_with_fallback(security.AUTH_REQUIRED_KEY) == "true"
    assert runtime_config.get_with_fallback(security.SIGN_IN_BACK_ON_KEY) == "1"
    security.set_auth_required(False)
    assert security.turn_sign_in_back_on_once() is False
    assert security.is_auth_required() is False


def test_the_owners_old_cookie_works_after_the_update(isolated_data_dir):
    security.set_password("correct horse")
    from sqlalchemy import text

    from arcadarr.db import SessionLocal

    with SessionLocal() as s:  # user 1 as migration 4 made it
        s.execute(text("UPDATE users SET session_version = 1 WHERE id = 1"))
        s.commit()
    runtime_config.set_value(security.AUTH_REQUIRED_KEY, "true")
    runtime_config.delete(security.SIGN_IN_BACK_ON_KEY)
    old = security.sign_session({"u": "admin"}, security.get_or_create_session_secret())
    with _start() as c:
        c.cookies.set(security.SESSION_COOKIE, old)
        assert c.get("/api/games").status_code == 200


@pytest.mark.requires_sqlite  # backups are SQLite's only (pg_dump on Postgres)
def test_restoring_a_backup_from_0_11_0_turns_sign_in_back_on(isolated_data_dir):
    from arcadarr.services import backup

    security.set_password("correct horse")
    runtime_config.set_value(security.AUTH_REQUIRED_KEY, "false")
    runtime_config.delete(security.SIGN_IN_BACK_ON_KEY)
    from pathlib import Path

    blob = Path(backup.run_backup()["path"]).read_bytes()  # holds "false" and no marker
    runtime_config.set_value(security.AUTH_REQUIRED_KEY, "true")
    runtime_config.set_value(security.SIGN_IN_BACK_ON_KEY, "1")
    backup.restore_bytes(blob)
    assert security.is_auth_required() is True


def test_reset_auth_then_restart_keeps_signin_on(isolated_data_dir, session, sample_platform):
    # An install with games and a password: the operator forgets it, runs
    # `arcadarr reset-auth`, and the container restarts before they make
    # a new account. The start-up check for installs from before 0.11
    # must not take this for one of those and open the app.
    from arcadarr.main import create_app
    from arcadarr.models import Game

    session.add(Game(title="Existing", slug="existing", platform_id=sample_platform.id))
    session.commit()
    security.set_password("correct horse")
    security.set_auth_required(True)

    security.reset_auth_state()

    with TestClient(create_app()) as c:  # the restart
        assert security.is_auth_required() is True
        assert security.needs_setup() is True
        assert c.get("/api/games").status_code == 401
        assert c.get("/api/security/status").json()["setup_required"] is True


# ---------- the opt-out behind a reverse proxy ----------


def _bypass_on():
    security.set_password("correct horse")
    security.set_auth_required(True)
    security.set_local_bypass(True)


def test_untrusted_proxy_on_the_docker_network_gets_no_bypass(isolated_data_dir):
    # A proxy container connects from the Docker bridge (a private
    # address) and passes on an internet visitor's address.
    _bypass_on()
    with _client_from("172.17.0.1") as c:
        assert c.get("/api/games", headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 401
        # A visitor who forges a home address gets nowhere either.
        res = c.get("/api/games", headers={"X-Forwarded-For": "192.168.1.10"})
        assert res.status_code == 401
        res = c.get("/api/security/status", headers={"X-Forwarded-For": "192.168.1.10"})
        assert res.json()["authenticated"] is False


@pytest.mark.parametrize("header", ["Forwarded", "X-Real-IP"])
def test_other_forwarding_headers_also_turn_off_the_bypass(isolated_data_dir, header):
    _bypass_on()
    with _client_from("172.17.0.1") as c:
        assert c.get("/api/games", headers={header: "192.168.1.10"}).status_code == 401


def test_trusted_proxy_passes_on_the_real_address(isolated_data_dir, monkeypatch):
    from arcadarr.config import settings

    monkeypatch.setattr(settings, "trusted_proxies", "172.17.0.1")
    _bypass_on()
    with _client_from("172.17.0.1") as c:
        assert c.get("/api/games", headers={"X-Forwarded-For": "192.168.1.10"}).status_code == 200
        assert c.get("/api/games", headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 401
        # A visitor's own header comes first; the proxy adds the real
        # address last, and that's the one we use.
        res = c.get("/api/games", headers={"X-Forwarded-For": "192.168.1.10, 203.0.113.9"})
        assert res.status_code == 401
        # Only X-Real-IP from a trusted proxy: the address is still the
        # proxy's own, so no bypass.
        assert c.get("/api/games", headers={"X-Real-IP": "192.168.1.10"}).status_code == 401


def test_trusted_proxy_range(isolated_data_dir, monkeypatch):
    from arcadarr.config import settings

    monkeypatch.setattr(settings, "trusted_proxies", "127.0.0.1, 172.18.0.0/16")
    _bypass_on()
    with _client_from("172.18.0.5") as c:
        assert c.get("/api/games", headers={"X-Forwarded-For": "192.168.1.10"}).status_code == 200
    with _client_from("172.19.0.5") as c:
        assert c.get("/api/games", headers={"X-Forwarded-For": "192.168.1.10"}).status_code == 401


def test_trust_everyone_never_allows_the_bypass_through_a_proxy(isolated_data_dir, monkeypatch):
    from arcadarr.config import settings

    monkeypatch.setattr(settings, "trusted_proxies", "*")
    _bypass_on()
    with _client_from("203.0.113.9") as c:
        assert c.get("/api/games", headers={"X-Forwarded-For": "192.168.1.10"}).status_code == 401
    # A home-network browser that talks to Arcadarr directly still works.
    with _client_from("192.168.1.10") as c:
        assert c.get("/api/games").status_code == 200


def test_forwarded_proto_only_from_a_trusted_proxy(isolated_data_dir, monkeypatch):
    from arcadarr.config import settings

    security.set_password("correct horse")
    security.set_auth_required(True)
    body = {"password": "correct horse"}
    https = {"X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.9"}
    with _client_from("172.17.0.1") as c:
        res = c.post("/api/security/login", json=body, headers=https)
        assert "secure" not in res.headers["set-cookie"].lower()
    monkeypatch.setattr(settings, "trusted_proxies", "172.17.0.1")
    with _client_from("172.17.0.1") as c:
        res = c.post("/api/security/login", json=body, headers=https)
        assert "secure" in res.headers["set-cookie"].lower()


def test_trusted_hosts_parsing():
    from arcadarr.proxy import TrustedHosts

    t = TrustedHosts("127.0.0.1, 172.18.0.0/16 ,::1")
    assert "127.0.0.1" in t
    assert "172.18.3.4" in t
    assert "::1" in t
    assert "::ffff:127.0.0.1" in t
    assert "172.17.0.1" not in t
    assert None not in t
    assert "203.0.113.9" in TrustedHosts("*")
    assert "anything" not in TrustedHosts("")


def test_access_log_and_rate_limit_ignore_a_forged_address():
    from types import SimpleNamespace

    from arcadarr.middleware import _client_ip

    req = SimpleNamespace(
        headers={"x-forwarded-for": "1.2.3.4"},
        client=SimpleNamespace(host="203.0.113.9"),
    )
    assert _client_ip(req) == "203.0.113.9"
