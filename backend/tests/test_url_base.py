"""URL base: Arcadarr under a sub-path (/arcadarr) behind a reverse proxy.
The default stays the root, so existing installs and RetroCouch are
unchanged."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

INDEX = """<!doctype html>
<html>
  <head>
    <link rel="icon" href="./favicon.svg" />
    <link rel="manifest" href="/manifest.webmanifest" />
    <script type="module" src="./assets/index-abc.js"></script>
  </head>
  <body><div id="root"></div></body>
</html>
"""

MANIFEST = {"name": "Arcadarr", "start_url": "/", "scope": "/", "icons": [{"src": "/favicon.svg"}]}


@pytest.fixture
def static(tmp_path, monkeypatch):
    from arcadarr import main

    site = tmp_path / "static"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(INDEX, encoding="utf-8")
    (site / "manifest.webmanifest").write_text(json.dumps(MANIFEST), encoding="utf-8")
    (site / "sw.js").write_text("// sw", encoding="utf-8")
    (site / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (site / "assets" / "index-abc.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setattr(main, "STATIC_DIR", site)
    return site


@pytest.fixture
def prefixed(isolated_data_dir, static, monkeypatch):
    from arcadarr import url_base
    from arcadarr.config import settings
    from arcadarr.main import create_app

    monkeypatch.setattr(settings, "url_base", "arcadarr/")
    with TestClient(create_app()) as c:
        yield c
    url_base.ACTIVE = ""


def test_normalize():
    from arcadarr.url_base import normalize

    assert normalize("") == normalize("/") == normalize(None) == ""
    assert normalize("arcadarr") == normalize("/arcadarr/") == "/arcadarr"
    assert normalize("/apps/arcadarr") == "/apps/arcadarr"
    for bad in ("/../x", "/a b", '/x"y'):
        with pytest.raises(ValueError):
            normalize(bad)


def test_api_docs_metrics_and_feed_under_the_prefix(prefixed):
    assert prefixed.get("/arcadarr/api/system/health").json()["status"] in ("ok", "degraded")
    assert prefixed.get("/arcadarr/api/games").status_code == 200
    assert prefixed.get("/arcadarr/metrics").status_code == 200
    assert prefixed.get("/arcadarr/api/calendar/feed.ics").status_code == 200
    docs = prefixed.get("/arcadarr/docs")
    assert docs.status_code == 200 and "/arcadarr/openapi.json" in docs.text
    assert prefixed.get("/arcadarr/openapi.json").status_code == 200
    assert prefixed.get("/arcadarr/api/couch/profiles").status_code in (200, 401)


def test_web_app_and_its_files_under_the_prefix(prefixed):
    for page in ("/arcadarr", "/arcadarr/", "/arcadarr/games/5"):
        res = prefixed.get(page)
        assert res.status_code == 200, page
        assert '<meta name="arcadarr-base" content="/arcadarr" />' in res.text
        assert 'src="/arcadarr/assets/index-abc.js"' in res.text
        assert 'href="/arcadarr/favicon.svg"' in res.text
        assert 'href="/arcadarr/manifest.webmanifest"' in res.text
    assert prefixed.get("/arcadarr/assets/index-abc.js").status_code == 200
    manifest = prefixed.get("/arcadarr/manifest.webmanifest").json()
    assert manifest["start_url"] == "/arcadarr/" and manifest["scope"] == "/arcadarr/"
    assert manifest["icons"][0]["src"] == "/arcadarr/favicon.svg"
    assert prefixed.get("/arcadarr/sw.js").headers["service-worker-allowed"] == "/arcadarr/"


def test_root_redirects_to_the_prefix(prefixed):
    res = prefixed.get("/", follow_redirects=False)
    assert res.status_code == 307 and res.headers["location"] == "/arcadarr/"


def test_websocket_under_the_prefix(prefixed):
    with prefixed.websocket_connect("/arcadarr/ws/events") as ws:
        assert ws is not None


def test_retrocouch_urls_carry_the_prefix(prefixed):
    from arcadarr import url_base

    assert url_base.prefix("/api/couch/games/3/cover") == "/arcadarr/api/couch/games/3/cover"


def test_default_is_the_root_and_unchanged(isolated_data_dir, static):
    from arcadarr import url_base
    from arcadarr.main import create_app

    with TestClient(create_app()) as c:
        assert url_base.ACTIVE == ""
        res = c.get("/")
        assert res.status_code == 200
        assert 'src="/assets/index-abc.js"' in res.text
        assert '<meta name="arcadarr-base" content="" />' in res.text
        assert c.get("/games/5").status_code == 200
        assert c.get("/manifest.webmanifest").json()["start_url"] == "/"
        assert c.get("/api/system/health").status_code == 200
    assert url_base.prefix("/api/couch/games/3/cover") == "/api/couch/games/3/cover"


def test_setting_saved_in_general_applies_after_restart(client, isolated_data_dir, static):
    from arcadarr import url_base
    from arcadarr.main import create_app

    res = client.put("/api/settings", json={"values": {"server.url_base": "arcadarr"}})
    assert res.status_code == 200
    state = client.get("/api/system/url-base").json()
    assert state == {
        "saved": "/arcadarr",
        "env": "",
        "active": "",
        "next": "/arcadarr",
        "restart_needed": True,
    }
    try:
        with TestClient(create_app()) as c:
            assert c.get("/arcadarr/api/system/health").status_code == 200
    finally:
        url_base.ACTIVE = ""
    assert client.put("/api/settings", json={"values": {"server.url_base": "/a b"}}).status_code == 400


def test_sign_in_rules_apply_under_the_prefix(isolated_data_dir, static, monkeypatch):
    from arcadarr import security, url_base
    from arcadarr.config import settings
    from arcadarr.main import create_app

    monkeypatch.setattr(settings, "url_base", "/arcadarr")
    security.set_password("correctpassword")
    security.set_auth_required(True)
    try:
        with TestClient(create_app()) as c:
            assert c.get("/arcadarr/api/games").status_code == 401
            assert c.get("/arcadarr/metrics").status_code == 401
            assert c.get("/arcadarr/games").status_code == 200  # the web app shows sign-in
            assert c.get("/arcadarr/assets/index-abc.js").status_code == 200
            assert set(c.get("/arcadarr/api/system/health").json()) <= {
                "status",
                "version",
                "app",
                "couch",
                "server_name",
                "instance",
                "database",
            }
            login = c.post("/arcadarr/api/security/login", json={"password": "correctpassword"})
            assert login.status_code == 200
            assert c.get("/arcadarr/api/games").status_code == 200
    finally:
        url_base.ACTIVE = ""
