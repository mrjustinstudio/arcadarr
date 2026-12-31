"""Roles (Admin and User): the route table, sessions, sign-in, reset-auth,
the migration from one account, and no paths for a User."""

from __future__ import annotations

import time

import pytest
from sqlalchemy import text
from starlette.routing import Mount, WebSocketRoute

from arcadarr import runtime_config, security, users
from arcadarr.db import SessionLocal
from arcadarr.models import User

# Every route of the app, and who may use it:
#   "user"  - a User may (an Admin always may);
#   "admin" - admins only;
#   "own"   - checks its own key (RetroCouch's lobby socket);
#   "open"  - open to anyone, like sign-in and a TV asking for its link
#             code (main.py AUTH_OPEN_EXACT); a User's answers still
#             carry no paths.
# A route that isn't here fails test_every_route_is_in_the_table: decide
# who may use it, and add it.
ROUTES = {
    ("GET", "/api/moving-over"): "admin",
    ("POST", "/api/moving-over/esde"): "admin",
    ("POST", "/api/moving-over/launchbox"): "admin",
    ("POST", "/api/moving-over/romm"): "admin",
    ("POST", "/api/moving-over/confirm"): "admin",
    ("POST", "/api/moving-over/cancel"): "admin",
    ("GET", "/api/moving-over/leftovers.csv"): "admin",
    ("GET", "/api/moving-over/players"): "admin",
    ("GET", "/api/moving-over/export.json"): "admin",
    ("GET", "/api/moving-over/export.csv"): "admin",
    ("DELETE", "/api/artwork/{artwork_id}"): "admin",
    ("DELETE", "/api/blocklist/{entry_id}"): "admin",
    ("DELETE", "/api/collections/{cid}"): "admin",
    ("DELETE", "/api/collections/{cid}/games/{game_id}"): "admin",
    ("DELETE", "/api/companions/{companion_id}"): "admin",
    ("DELETE", "/api/couch/admin/profiles/{pid}"): "admin",
    ("DELETE", "/api/couch/admin/profiles/{pid}/games/{gid}/saves/{kind}/{slot}"): "admin",
    ("DELETE", "/api/couch/devices/{device_id}"): "admin",
    ("DELETE", "/api/couch/profiles/{pid}"): "admin",
    ("DELETE", "/api/couch/profiles/{pid}/games/{gid}/saves/{kind}/{slot}"): "admin",
    ("DELETE", "/api/federation/indexers/{entry_id}"): "admin",
    ("DELETE", "/api/franchises/{fid}"): "admin",
    ("DELETE", "/api/games/{game_id}"): "admin",
    ("DELETE", "/api/library-folders/{folder_id}"): "admin",
    ("DELETE", "/api/monitor-rules/{rule_id}"): "admin",
    ("DELETE", "/api/quality/{profile_id}"): "admin",
    ("DELETE", "/api/queue/{info_hash}"): "admin",
    ("DELETE", "/api/releases/{release_id}"): "admin",
    ("DELETE", "/api/security/api-keys/{key_id}"): "admin",
    ("DELETE", "/api/system/backups/{name}"): "admin",
    ("DELETE", "/api/system/dats/sources/{source_id}"): "admin",
    ("DELETE", "/api/system/logs"): "admin",
    ("DELETE", "/api/users/{user_id}"): "admin",
    ("DELETE", "/api/webhooks/{webhook_id}"): "admin",
    ("GET", "/api/artwork/{artwork_id}"): "user",
    ("GET", "/api/covers"): "user",
    ("GET", "/api/blocklist"): "admin",
    ("GET", "/api/calendar"): "user",
    ("GET", "/api/calendar/feed.ics"): "user",
    ("GET", "/api/collections"): "user",
    ("GET", "/api/collections/{cid}/games"): "user",
    ("GET", "/api/companions/{companion_id}/download"): "admin",
    ("GET", "/api/couch/admin/profiles"): "admin",
    ("GET", "/api/couch/admin/profiles/{pid}/games/{gid}/saves/{kind}/{slot}/screenshot"): "admin",
    ("GET", "/api/couch/admin/profiles/{pid}/saves"): "admin",
    ("GET", "/api/couch/admin/settings"): "admin",
    ("GET", "/api/couch/devices"): "admin",
    ("GET", "/api/couch/games/{game_id}"): "admin",
    ("GET", "/api/couch/games/{game_id}/cover"): "admin",
    ("GET", "/api/couch/games/{game_id}/rom"): "admin",
    ("GET", "/api/couch/link/pending"): "admin",
    ("GET", "/api/couch/lobbies"): "admin",
    ("GET", "/api/couch/lobbies/{lobby_id}"): "admin",
    ("GET", "/api/couch/profiles"): "admin",
    ("GET", "/api/couch/profiles/{pid}/games/{gid}/saves"): "admin",
    ("GET", "/api/couch/profiles/{pid}/games/{gid}/saves/{kind}/{slot}"): "admin",
    ("GET", "/api/couch/profiles/{pid}/games/{gid}/saves/{kind}/{slot}/screenshot"): "admin",
    ("GET", "/api/couch/profiles/{pid}/recent"): "admin",
    ("GET", "/api/couch/systems"): "admin",
    ("GET", "/api/couch/systems/{slug}/games"): "admin",
    ("GET", "/api/couch/systems/{slug}/top"): "admin",
    ("GET", "/api/discover"): "user",
    ("GET", "/api/download-clients"): "admin",
    ("GET", "/api/editions/{edition_id}/launch-command"): "admin",
    ("GET", "/api/federation/indexers"): "admin",
    ("GET", "/api/federation/registry-url"): "admin",
    ("GET", "/api/franchises"): "user",
    ("GET", "/api/franchises/{fid}/games"): "user",
    ("GET", "/api/games"): "user",
    ("GET", "/api/games/{game_id}"): "user",
    ("GET", "/api/games/{game_id}/artwork"): "user",
    ("GET", "/api/games/{game_id}/companions"): "admin",
    ("GET", "/api/games/{game_id}/cover"): "user",
    ("GET", "/api/games/{game_id}/files"): "admin",
    ("GET", "/api/games/{game_id}/releases"): "admin",
    ("GET", "/api/games/{game_id}/screenshot"): "user",
    ("GET", "/api/games/{game_id}/search-indexers"): "admin",
    ("GET", "/api/history"): "user",
    ("GET", "/api/import/library-scan"): "admin",
    ("GET", "/api/indexers"): "admin",
    ("GET", "/api/indexers/cardigann/errors"): "admin",
    ("GET", "/api/indexers/health"): "admin",
    ("GET", "/api/indexers/search"): "admin",
    ("GET", "/api/library-folders"): "user",
    ("GET", "/api/lists/export"): "admin",
    ("GET", "/api/lists/sources"): "admin",
    ("GET", "/api/metadata/box-art"): "admin",
    ("GET", "/api/metadata/lookup"): "admin",
    ("GET", "/api/metadata/providers"): "admin",
    ("GET", "/api/metadata/search"): "admin",
    ("GET", "/api/monitor-rules"): "admin",
    ("GET", "/api/notifications"): "admin",
    ("GET", "/api/platforms"): "user",
    ("GET", "/api/platforms/{slug}"): "user",
    ("GET", "/api/platforms/{slug}/completeness"): "user",
    ("GET", "/api/platforms/{slug}/gamelist.xml"): "admin",
    ("GET", "/api/processing/capabilities"): "admin",
    ("GET", "/api/quality"): "admin",
    ("GET", "/api/quality-presets"): "admin",
    ("GET", "/api/quality/{profile_id}"): "admin",
    ("GET", "/api/queue"): "admin",
    ("GET", "/api/retroachievements/games/{ra_game_id}"): "user",
    ("GET", "/api/retroachievements/status"): "user",
    ("GET", "/api/search"): "user",
    ("GET", "/api/security/api-key"): "admin",
    ("GET", "/api/security/api-keys"): "admin",
    ("GET", "/api/security/status"): "open",
    ("GET", "/api/settings"): "admin",
    ("GET", "/api/system/audit/issues"): "admin",
    ("GET", "/api/system/backups"): "admin",
    ("GET", "/api/system/backups/{name}/download"): "admin",
    ("GET", "/api/system/dats"): "admin",
    ("GET", "/api/system/dats/sources"): "admin",
    ("GET", "/api/system/health"): "open",
    ("GET", "/api/system/library-dir"): "admin",
    ("GET", "/api/system/lifecycle"): "admin",
    ("GET", "/api/system/logs"): "admin",
    ("GET", "/api/system/logs/files"): "admin",
    ("GET", "/api/system/logs/files/{name}"): "admin",
    ("GET", "/api/system/loops"): "admin",
    ("GET", "/api/system/status"): "admin",  # jobs, database: admins only
    ("GET", "/api/system/update"): "admin",
    ("GET", "/api/system/update/releases"): "admin",
    ("GET", "/api/system/url-base"): "user",
    ("GET", "/api/system/version"): "user",
    ("GET", "/api/system/wizard/presets"): "admin",
    ("GET", "/api/system/wizard/state"): "user",
    ("GET", "/api/users"): "admin",
    ("GET", "/api/users/events"): "admin",
    ("GET", "/api/users/me"): "user",
    ("GET", "/api/wanted"): "user",
    ("GET", "/api/wanted/cutoff"): "user",
    ("GET", "/api/wanted/search-all"): "admin",
    ("GET", "/api/webhooks"): "admin",
    ("GET", "/docs"): "admin",
    ("GET", "/docs/oauth2-redirect"): "admin",
    ("GET", "/metrics"): "user",
    ("GET", "/openapi.json"): "admin",
    ("GET", "/redoc"): "admin",
    ("PATCH", "/api/collections/{cid}"): "admin",
    ("PATCH", "/api/couch/admin/profiles/{pid}"): "admin",
    ("PATCH", "/api/couch/devices/{device_id}"): "admin",
    ("PATCH", "/api/couch/profiles/{pid}"): "admin",
    ("PATCH", "/api/games/{game_id}"): "admin",
    ("PATCH", "/api/library-folders/{folder_id}"): "admin",
    ("PATCH", "/api/monitor-rules/{rule_id}"): "admin",
    ("PATCH", "/api/platforms/{slug}"): "admin",
    ("PATCH", "/api/quality/{profile_id}"): "admin",
    ("PATCH", "/api/users/{user_id}"): "admin",
    ("POST", "/api/collections"): "admin",
    ("POST", "/api/collections/{cid}/games"): "admin",
    ("POST", "/api/collections/{cid}/monitor"): "admin",
    ("POST", "/api/couch/admin/profiles"): "admin",
    ("POST", "/api/couch/link/approve"): "admin",
    ("POST", "/api/couch/link/deny"): "admin",
    ("POST", "/api/couch/link/poll"): "open",
    ("POST", "/api/couch/link/start"): "open",
    ("POST", "/api/couch/lobbies"): "admin",
    ("POST", "/api/couch/lobbies/{lobby_id}/join"): "admin",
    ("POST", "/api/couch/lobbies/{lobby_id}/leave"): "admin",
    ("POST", "/api/couch/profiles"): "admin",
    ("POST", "/api/couch/profiles/{pid}/played"): "admin",
    ("POST", "/api/couch/profiles/{pid}/unlock"): "admin",
    ("POST", "/api/discover/{discover_id}/add"): "admin",
    ("POST", "/api/discover/{discover_id}/dismiss"): "admin",
    ("POST", "/api/discover/{discover_id}/restore"): "admin",
    ("POST", "/api/download-clients/test/{name}"): "admin",
    ("POST", "/api/editions/{edition_id}/apply-patch"): "admin",
    ("POST", "/api/editions/{edition_id}/assign-release"): "admin",
    ("POST", "/api/federation/indexers/{entry_id}/install"): "admin",
    ("POST", "/api/franchises"): "admin",
    ("POST", "/api/games"): "admin",
    ("POST", "/api/games/bulk"): "admin",
    ("POST", "/api/games/{game_id}/artwork"): "admin",
    ("POST", "/api/games/{game_id}/companions"): "admin",
    ("POST", "/api/games/{game_id}/cover"): "admin",
    ("POST", "/api/games/{game_id}/refresh"): "admin",
    ("POST", "/api/games/{game_id}/releases"): "admin",
    ("POST", "/api/games/{game_id}/search"): "admin",
    ("POST", "/api/games/{game_id}/search-again"): "admin",
    ("POST", "/api/import/library-scan"): "admin",
    ("POST", "/api/import/library-scan/stop"): "admin",
    ("POST", "/api/import/run"): "admin",
    ("POST", "/api/import/scan"): "admin",
    ("POST", "/api/indexers/cardigann/refresh"): "admin",
    ("POST", "/api/indexers/test/prowlarr"): "admin",
    ("POST", "/api/library-folders"): "admin",
    ("POST", "/api/library-folders/{folder_id}/empty"): "admin",
    ("POST", "/api/library-folders/{folder_id}/scan"): "admin",
    ("POST", "/api/lists/import"): "admin",
    ("POST", "/api/lists/import-csv"): "admin",
    ("POST", "/api/lists/sources/sync"): "admin",
    ("POST", "/api/lists/sources/{name}/test"): "admin",
    ("POST", "/api/metadata/box-art"): "admin",
    ("POST", "/api/metadata/test/{provider}"): "admin",
    ("POST", "/api/monitor-rules"): "admin",
    ("POST", "/api/notifications/test/{name}"): "admin",
    ("POST", "/api/platforms/gamelists/write"): "admin",
    ("POST", "/api/platforms/{slug}/completeness/want"): "admin",
    ("POST", "/api/quality"): "admin",
    ("POST", "/api/quality-presets/apply"): "admin",
    ("POST", "/api/retroachievements/test"): "admin",
    ("POST", "/api/security/api-key/rotate"): "admin",
    ("POST", "/api/security/api-keys"): "admin",
    ("POST", "/api/security/api-keys/{key_id}/revoke"): "admin",
    ("POST", "/api/security/login"): "open",
    ("POST", "/api/security/logout"): "open",
    ("POST", "/api/security/password"): "admin",
    ("POST", "/api/system/audit/auto-fix"): "admin",
    ("POST", "/api/system/backups"): "admin",
    ("POST", "/api/system/backups/restore-upload"): "admin",
    ("POST", "/api/system/backups/{name}/restore"): "admin",
    ("POST", "/api/system/dats/refresh"): "admin",
    ("POST", "/api/system/dats/sources"): "admin",
    ("POST", "/api/system/dats/sources/run-now"): "admin",
    ("POST", "/api/system/dats/upload"): "admin",
    ("POST", "/api/system/loops/{name}/run"): "admin",
    ("POST", "/api/system/restart"): "admin",
    ("POST", "/api/system/shutdown"): "admin",
    ("POST", "/api/system/update/check"): "admin",
    ("POST", "/api/system/wizard/complete"): "admin",
    ("POST", "/api/system/wizard/reset"): "admin",
    ("POST", "/api/users"): "admin",
    ("POST", "/api/users/me/password"): "user",
    ("PUT", "/api/users/me/language"): "user",
    ("POST", "/api/users/{user_id}/password"): "admin",
    ("POST", "/api/wanted/search-all"): "admin",
    ("POST", "/api/webhooks"): "admin",
    ("POST", "/api/webhooks/incoming/{name}"): "admin",
    ("POST", "/api/webhooks/{webhook_id}/rotate-token"): "admin",
    ("PUT", "/api/couch/admin/settings"): "admin",
    ("PUT", "/api/couch/profiles/{pid}/games/{gid}/saves/{kind}/{slot}"): "admin",
    ("PUT", "/api/couch/profiles/{pid}/games/{gid}/saves/{kind}/{slot}/screenshot"): "admin",
    ("PUT", "/api/federation/registry-url"): "admin",
    ("PUT", "/api/library-folders/defaults"): "admin",
    ("PUT", "/api/security/auth-required"): "admin",
    ("PUT", "/api/security/local-bypass"): "admin",
    ("PUT", "/api/settings"): "admin",
    ("WS", "/api/couch/lobbies/{lobby_id}/ws"): "own",
    ("WS", "/ws/events"): "admin",
}

# The page shell (index.html, icons, the service worker) is served to anyone
# and carries no data; it exists only once the frontend is built.
COVERED = ("/api/", "/ws/", "/docs", "/redoc", "/openapi.json", "/metrics")


def _all_routes(app):
    out = []

    def walk(routes):
        for r in routes:
            if type(r).__name__ == "_IncludedRouter":
                walk(r.original_router.routes)
            elif isinstance(r, WebSocketRoute) or type(r).__name__ == "APIWebSocketRoute":
                out.append(("WS", r.path))
            elif isinstance(r, Mount):
                out.append(("MOUNT", r.path))
            else:
                for m in sorted((getattr(r, "methods", None) or {"GET"}) - {"HEAD"}):
                    out.append((m, r.path))

    walk(app.routes)
    return sorted(set(out))


def _covered(path: str) -> bool:
    return path.startswith(COVERED) or path in ("/docs", "/redoc", "/openapi.json", "/metrics")


def test_open_routes_are_the_middlewares(client):
    assert client.app.state.open_paths >= {p for (m, p), v in ROUTES.items() if v == "open"}


def test_every_route_is_in_the_table(client):
    routes = {r for r in _all_routes(client.app) if _covered(r[1])}
    missing = sorted(routes - set(ROUTES))
    assert not missing, f"Routes not in the role table (tests/test_users.py ROUTES): {missing}"
    gone = sorted(set(ROUTES) - routes)
    assert not gone, f"Routes in the table that no longer exist: {gone}"
    # The table has to include the sockets and the API docs.
    assert (
        ("WS", "/ws/events") in ROUTES and ("GET", "/docs") in ROUTES and ("GET", "/openapi.json") in ROUTES
    )


@pytest.mark.parametrize(
    "method,path", sorted(k for k, v in ROUTES.items() if k[0] not in ("WS", "MOUNT") and v != "open")
)
def test_allowed_matches_the_table(method, path):
    assert users.allowed(users.USER, method, path) is (ROUTES[(method, path)] == "user")
    assert users.allowed(users.ADMIN, method, path) is True


# ---- helpers ------------------------------------------------------------------


def _signed_in(client, name, password, role):
    with SessionLocal() as s:
        if users.count_users(s) == 0:
            users.create_first_admin(s, "admin", "first-admin-pass")
        u = users.by_name(s, name) or users.add_user(s, users.SYSTEM, name, password, role)
    r = client.post("/api/security/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return u


@pytest.fixture
def signin_on(client, monkeypatch):
    monkeypatch.setenv("ARCADARR_DISABLE_RATE_LIMIT", "1")
    runtime_config.set_value(security.AUTH_REQUIRED_KEY, "true")
    yield client


def _fill(path: str) -> str:
    import re

    return re.sub(r"\{[^}]+\}", "1", path)


def test_a_user_is_refused_every_admin_route(signin_on):
    client = signin_on
    _signed_in(client, "kid", "kid-password", users.USER)
    for (method, path), kind in sorted(ROUTES.items()):
        if kind != "admin" or method in ("WS", "MOUNT"):
            continue
        r = client.request(method, _fill(path), json={} if method != "GET" else None)
        assert r.status_code == 403, (method, path, r.status_code)


def test_a_user_reaches_the_read_routes(signin_on, sample_game):
    client = signin_on
    _signed_in(client, "kid", "kid-password", users.USER)
    for (method, path), kind in sorted(ROUTES.items()):
        if kind != "user" or method != "GET":
            continue
        r = client.get(_fill(path))
        assert r.status_code != 403, (path, r.text)


def test_a_user_gets_no_paths(signin_on, session, sample_game):
    from arcadarr.models import Edition

    session.add(
        Edition(game_id=sample_game.id, file_path="/srv/roms/snes/Secret Path (USA).sfc", file_size=9)
    )
    session.commit()
    client = signin_on
    _signed_in(client, "kid", "kid-password", users.USER)
    body = client.get(f"/api/games/{sample_game.id}").text
    assert "/srv/roms" not in body
    assert "Secret Path (USA).sfc" in body  # the file's name is kept
    folders = client.get("/api/library-folders").json()["folders"]
    assert folders and all("path" not in f for f in folders)
    assert {"id", "name", "online"} <= set(folders[0])
    health = client.get("/api/system/health").json()
    assert "checks" not in health  # the public part only


def test_a_user_cant_open_live_events(signin_on):
    client = signin_on
    _signed_in(client, "kid", "kid-password", users.USER)
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/events") as ws:
            ws.receive_text()


def test_scrub_keeps_pictures_and_names():
    data = {
        "cover_url": "/api/games/1/cover",
        "file_path": "C:\\roms\\a.sfc",
        "nested": [{"release_url": "x"}],
    }
    assert users.scrub(data) == {"cover_url": "/api/games/1/cover", "file_name": "a.sfc", "nested": [{}]}


# ---- sign-in ------------------------------------------------------------------


def test_one_person_signs_in_with_no_name(signin_on):
    security.set_password("only-one-pass")
    r = signin_on.post("/api/security/login", json={"password": "only-one-pass"})
    assert r.status_code == 200 and r.json()["username"] == "admin"
    assert signin_on.get("/api/security/status").json()["name_required"] is False


def test_two_people_need_a_name(signin_on):
    security.set_password("only-one-pass")
    with SessionLocal() as s:
        users.add_user(s, users.SYSTEM, "kid", "kid-password", users.USER)
    assert signin_on.get("/api/security/status").json()["name_required"] is True
    r = signin_on.post("/api/security/login", json={"password": "only-one-pass"})
    assert r.status_code == 401 and r.json()["detail"] == "Wrong name or password."
    r = signin_on.post("/api/security/login", json={"username": "Admin", "password": "only-one-pass"})
    assert r.status_code == 200


def test_wrong_name_and_wrong_password_look_the_same(signin_on):
    security.set_password("only-one-pass")
    a = signin_on.post("/api/security/login", json={"username": "nobody", "password": "x" * 9})
    b = signin_on.post("/api/security/login", json={"username": "admin", "password": "x" * 9})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json() == {"detail": "Wrong name or password."}


def test_a_missing_name_costs_the_same_password_work(monkeypatch):
    calls = []
    real = security.verify_password

    def counted(pw, hashed):
        calls.append(hashed.split("$")[1])
        return real(pw, hashed)

    monkeypatch.setattr(security, "verify_password", counted)
    security.set_password("only-one-pass")
    with SessionLocal() as s:
        users.authenticate(s, "nobody", "wrong-password")
        users.authenticate(s, "admin", "wrong-password")
    assert calls[0] == calls[1] == str(security.PBKDF2_ITERATIONS)


def test_the_name_limit_slows_down_and_never_locks():
    from arcadarr.login_throttle import NameSlowdown

    now = [0.0]
    slow = NameSlowdown(clock=lambda: now[0])
    for _ in range(3):
        slow.failed("admin")
    assert slow.delay("admin") == 0.5
    for _ in range(20):
        slow.failed("admin")
    assert slow.delay("admin") == slow.max_delay  # a few seconds, never "locked"
    assert slow.delay("someone-else") == 0
    slow.succeeded("admin")
    assert slow.delay("admin") == 0


# ---- sessions -----------------------------------------------------------------


def test_a_role_change_signs_that_person_out(signin_on):
    u = _signed_in(signin_on, "kid", "kid-password", users.ADMIN)
    assert signin_on.get("/api/settings").status_code == 200
    with SessionLocal() as s:
        users.set_role(s, users.SYSTEM, u.id, users.USER)
    assert signin_on.get("/api/settings").status_code == 401


def test_an_old_cookie_works_for_user_1_until_the_password_changes(signin_on):
    security.set_password("only-one-pass")  # user 1, session_version bumped by the set
    with SessionLocal() as s:
        s.execute(text("UPDATE users SET session_version = 1 WHERE id = 1"))
        s.commit()
    old = security.sign_session({"u": "admin"}, security.get_or_create_session_secret())
    signin_on.cookies.set(security.SESSION_COOKIE, old)
    assert signin_on.get("/api/settings").status_code == 200
    with SessionLocal() as s:
        users.reset_password(s, users.SYSTEM, 1, "a-new-password")
    assert signin_on.get("/api/settings").status_code == 401


@pytest.mark.parametrize("new_role", [users.ADMIN, users.USER])
def test_a_removed_persons_cookie_doesnt_open_the_next_persons_account(signin_on, new_role):
    """SQLite gives a removed person's id to the next person added. Their old
    cookie must not open the new account."""
    client = signin_on
    old = _signed_in(client, "old-friend", "old-friend-pass", users.USER)
    assert client.get("/api/users/me").json()["username"] == "old-friend"
    kept = client.cookies.get(security.SESSION_COOKIE)
    with SessionLocal() as s:
        users.delete_user(s, users.SYSTEM, old.id)
    with SessionLocal() as s:
        new = users.add_user(s, users.SYSTEM, "new-person", "new-person-pass", new_role)
        if new.id != old.id:  # Postgres never gives an id again: do it by hand
            from sqlalchemy import update

            from arcadarr.models import User

            s.execute(update(User).where(User.id == new.id).values(id=old.id))
            s.commit()
            new = s.get(User, old.id)
        assert new.id == old.id  # the id really is given again
        assert new.session_version != 1
    client.cookies.clear()
    client.cookies.set(security.SESSION_COOKIE, kept)
    assert client.get("/api/users/me").status_code == 401
    assert client.get("/api/users").status_code == 401
    assert client.get("/api/games").status_code == 401


def test_new_people_start_at_a_random_session_number():
    with SessionLocal() as s:
        first = users.create_first_admin(s, "admin", "first-admin-pass")
        others = [users.add_user(s, users.SYSTEM, f"p{i}", "a-password-1", users.USER) for i in range(5)]
        numbers = [first.session_version] + [u.session_version for u in others]
    assert all(2 <= n < 2**31 for n in numbers)
    assert len(set(numbers)) == len(numbers)


def test_the_owners_cookie_from_before_roles_works_after_migration_4(signin_on):
    from arcadarr import migrations
    from arcadarr.db import get_engine

    with SessionLocal() as s:
        s.execute(text("DELETE FROM users"))
        s.commit()
    runtime_config.set_value(security.PASSWORD_HASH_KEY, security.hash_password("from-before-roles"))
    with get_engine().begin() as conn:
        migrations._users(conn)
    old = security.sign_session({"u": "admin"}, security.get_or_create_session_secret())
    signin_on.cookies.set(security.SESSION_COOKIE, old)
    me = signin_on.get("/api/users/me")
    assert me.status_code == 200 and me.json()["role"] == users.ADMIN


def test_the_account_made_from_the_old_setting_keeps_old_cookies(signin_on):
    with SessionLocal() as s:
        s.execute(text("DELETE FROM users"))
        s.commit()
    runtime_config.set_value(security.PASSWORD_HASH_KEY, security.hash_password("from-before-roles"))
    assert security.has_password()  # _ensure_users makes user 1
    with SessionLocal() as s:
        assert s.get(User, 1).session_version == 1
    old = security.sign_session({"u": "admin"}, security.get_or_create_session_secret())
    signin_on.cookies.set(security.SESSION_COOKIE, old)
    assert signin_on.get("/api/users/me").status_code == 200


def test_user_1s_password_is_kept_in_the_old_setting(signin_on):
    security.set_password("only-one-pass")
    with SessionLocal() as s:
        users.reset_password(s, users.SYSTEM, 1, "a-new-password")
        stored = s.get(User, 1).password_hash
    assert runtime_config.get_with_fallback(security.PASSWORD_HASH_KEY) == stored


# ---- the bypass ---------------------------------------------------------------


def test_a_signed_in_user_keeps_their_role_at_home(signin_on, monkeypatch):
    _signed_in(signin_on, "kid", "kid-password", users.USER)
    security.set_local_bypass(True)
    monkeypatch.setattr(security, "is_local_address", lambda host: True)
    assert signin_on.get("/api/settings").status_code == 403
    signin_on.cookies.clear()
    assert signin_on.get("/api/settings").status_code == 200  # signed out at home: an admin


def test_bypass_with_two_people_warns(signin_on):
    from arcadarr.services import health_checks

    _signed_in(signin_on, "kid", "kid-password", users.USER)
    security.set_local_bypass(True)
    assert [c["id"] for c in health_checks._sign_in()] == ["local_bypass_roles"]
    assert signin_on.get("/api/security/status").json()["bypass_warning"] is True


# ---- Settings > Users ---------------------------------------------------------


def test_the_last_admin_cant_be_removed_or_demoted():
    security.set_password("only-one-pass")
    with SessionLocal() as s:
        with pytest.raises(users.UserError):
            users.set_role(s, users.SYSTEM, 1, users.USER)
        with pytest.raises(users.UserError):
            users.delete_user(s, users.SYSTEM, 1)


def test_users_page_says_my_name_and_records_changes(signin_on):
    _signed_in(signin_on, "admin", "first-admin-pass", users.ADMIN)
    body = signin_on.get("/api/users").json()
    assert body["my_name"] == "admin"
    r = signin_on.post("/api/users", json={"username": "kid", "password": "kid-password", "role": "user"})
    assert r.status_code == 201
    events = signin_on.get("/api/users/events").json()["events"]
    assert events[0]["action"] == "user added" and events[0]["actor"] == "admin"
    assert "kid-password" not in str(events)


def test_a_user_changes_their_own_password(signin_on):
    _signed_in(signin_on, "kid", "kid-password", users.USER)
    r = signin_on.post(
        "/api/users/me/password", json={"current_password": "kid-password", "new_password": "kid-password-2"}
    )
    assert r.status_code == 200
    assert signin_on.get("/api/users/me").json()["username"] == "kid"  # still signed in


# ---- reset-auth -----------------------------------------------------------------


def test_reset_auth_resets_one_admin_and_others_keep_theirs(signin_on):
    security.set_password("only-one-pass")
    with SessionLocal() as s:
        users.add_user(s, users.SYSTEM, "kid", "kid-password", users.USER)
    assert security.reset_auth_state() == "admin"
    status = signin_on.get("/api/security/status").json()
    assert status["reset_for"] == "admin"
    # The other person still signs in while the admin sets a new password.
    r = signin_on.post("/api/security/login", json={"username": "kid", "password": "kid-password"})
    assert r.status_code == 200
    signin_on.cookies.clear()
    assert (
        signin_on.post("/api/security/password", json={"new_password": "brand-new-pass"}).status_code == 200
    )
    r = signin_on.post("/api/security/login", json={"username": "admin", "password": "brand-new-pass"})
    assert r.status_code == 200


def test_reset_auth_works_when_every_admin_is_locked_out(signin_on):
    security.set_password("only-one-pass")
    with SessionLocal() as s:
        users.add_user(s, users.SYSTEM, "second", "second-pass", users.ADMIN)
    security.reset_auth_state("second")
    security.reset_auth_state("admin")
    assert signin_on.get("/api/security/status").json()["setup_required"] is True
    assert (
        signin_on.post("/api/security/password", json={"new_password": "brand-new-pass"}).status_code == 200
    )
    with SessionLocal() as s:
        assert users.authenticate(s, "admin", "brand-new-pass") is not None
        assert users.authenticate(s, "second", "second-pass") is None  # still to be set


def test_reset_one_of_two_admins_while_the_other_is_signed_in(signin_on):
    security.set_password("only-one-pass")
    with SessionLocal() as s:
        users.add_user(s, users.SYSTEM, "second", "second-pass", users.ADMIN)
    r = signin_on.post("/api/security/login", json={"username": "admin", "password": "only-one-pass"})
    assert r.status_code == 200
    assert security.reset_auth_state("second") == "second"
    # The signed-in admin changes their own password, not the reset one's.
    r = signin_on.post(
        "/api/security/password", json={"current_password": "only-one-pass", "new_password": "admin-pass-2"}
    )
    assert r.status_code == 200, r.text
    with SessionLocal() as s:
        assert users.authenticate(s, "admin", "admin-pass-2") is not None
        assert users.needs_password(s).username == "second"
    # Signed out, the sign-in page sets the reset admin's password.
    signin_on.cookies.clear()
    assert signin_on.get("/api/security/status").json()["reset_for"] == "second"
    assert signin_on.post("/api/security/password", json={"new_password": "second-pass-2"}).status_code == 200
    r = signin_on.post("/api/security/login", json={"username": "second", "password": "second-pass-2"})
    assert r.status_code == 200


def test_reset_auth_refuses_a_name_that_isnt_an_admin():
    security.set_password("only-one-pass")
    with pytest.raises(users.UserError):
        security.reset_auth_state("nobody")


# ---- the migration ---------------------------------------------------------------


def test_todays_account_becomes_user_1_admin():
    from arcadarr import migrations

    legacy = security.hash_password("from-before-roles")
    with SessionLocal() as s:
        s.execute(text("DELETE FROM users"))
        s.commit()
    runtime_config.set_value(security.PASSWORD_HASH_KEY, legacy)
    from arcadarr.db import get_engine

    with get_engine().begin() as conn:
        migrations._users(conn)
    with SessionLocal() as s:
        u = s.get(User, 1)
        assert (u.username, u.role, u.password_hash) == ("admin", "admin", legacy)
        assert users.authenticate(s, "", "from-before-roles") is not None


def test_slow_password_work_is_not_noticeable():
    started = time.monotonic()
    security.hash_password("x" * 8)
    assert time.monotonic() - started < 5


def _app_pages() -> list[str]:
    import re
    from pathlib import Path

    app = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "App.jsx").read_text(encoding="utf-8")
    return sorted({p for p in re.findall(r'path="([^"]*)"', app) if ":" not in p and "*" not in p})


def test_a_user_can_open_or_refresh_every_page(signin_on):
    """A User refreshing /games got the "Only admins" JSON instead of the app."""
    client = signin_on
    _signed_in(client, "kid", "kid-password", users.USER)
    pages = _app_pages()
    assert "/games" in pages and "/settings" in pages
    for page in [*pages, "/settings/users", "/games?game=1", "/no-such-page"]:
        for method in ("GET", "HEAD"):
            r = client.request(method, page)
            assert r.status_code != 403, (method, page)
            assert "Only admins" not in r.text, (method, page)
    assert client.post("/settings", json={}).status_code in (403, 404, 405)  # pages are read only
    assert client.get("/api/settings").status_code == 403  # the API still decides
