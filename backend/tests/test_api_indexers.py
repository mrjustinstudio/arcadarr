"""/api/indexers — list, test, search aggregation, Cardigann lifecycle."""

from __future__ import annotations

from textwrap import dedent

import pytest

from arcadarr import runtime_config
from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer
from arcadarr.services import indexer_registry


@pytest.fixture(autouse=True)
def reset_cardigann_cache():
    indexer_registry.clear_cache()
    yield
    indexer_registry.clear_cache()


def test_list_indexers_default(client):
    rows = client.get("/api/indexers").json()
    assert any(r["kind"] == "prowlarr" for r in rows)
    pw = next(r for r in rows if r["kind"] == "prowlarr")
    assert pw["configured"] is False


def test_list_indexers_marks_prowlarr_configured(client):
    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")
    pw = next(r for r in client.get("/api/indexers").json() if r["kind"] == "prowlarr")
    assert pw["configured"] is True


def test_test_prowlarr_unconfigured(client):
    res = client.post("/api/indexers/test/prowlarr").json()
    assert res["ok"] is False
    assert "not configured" in res["message"]


def test_test_prowlarr_calls_underlying_method(client, monkeypatch):
    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")
    monkeypatch.setattr(
        ProwlarrIndexer, "test_connection", lambda self: (True, "Connected to Prowlarr 1.0.")
    )
    res = client.post("/api/indexers/test/prowlarr").json()
    assert res["ok"] is True
    assert "1.0" in res["message"]


def test_search_400_when_nothing_configured(client):
    res = client.get("/api/indexers/search?q=mario")
    assert res.status_code == 400


def test_search_aggregates_prowlarr_results(client, monkeypatch):
    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")

    def fake_get(self, path, params=None):
        if path.endswith("/system/status"):
            return {"version": "1.0"}
        return [{"title": "Mario (USA)", "size": 1024, "seeders": 5,
                 "downloadUrl": "magnet:abc", "infoHash": "abc"}]

    monkeypatch.setattr(ProwlarrIndexer, "_get", fake_get)

    body = client.get("/api/indexers/search?q=mario&platform=n64").json()
    assert len(body) == 1
    assert body[0]["title"] == "Mario (USA)"
    assert body[0]["info_hash"] == "abc"


def test_cardigann_refresh_loads_definitions(client, isolated_data_dir):
    indexers_dir = isolated_data_dir / "indexers"
    indexers_dir.mkdir(exist_ok=True)
    (indexers_dir / "site.yaml").write_text(dedent("""\
        id: x
        name: X Site
        links: ["https://x.test"]
        search:
          paths:
            - { path: /, method: get }
          fields:
            title: { selector: a }
    """))
    rows = client.post("/api/indexers/cardigann/refresh").json()
    cardigann = [r for r in rows if r["kind"] == "cardigann"]
    assert any(r["name"] == "X Site" for r in cardigann)


def test_cardigann_errors_endpoint_lists_load_failures(client, isolated_data_dir):
    indexers_dir = isolated_data_dir / "indexers"
    indexers_dir.mkdir(exist_ok=True)
    (indexers_dir / "broken.yaml").write_text("not: a: cardigann: definition")
    client.post("/api/indexers/cardigann/refresh")
    errors = client.get("/api/indexers/cardigann/errors").json()
    assert any("broken.yaml" in e["path"] for e in errors)


def test_search_aggregates_across_prowlarr_and_cardigann(client, isolated_data_dir, monkeypatch):
    """Both sources contribute results; dedupe handles same-title-same-indexer collisions."""
    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")

    monkeypatch.setattr(
        ProwlarrIndexer,
        "_get",
        lambda self, path, params=None: [
            {"title": "Mario (USA)", "indexer": "prowlarr-rome",
             "size": 1, "downloadUrl": "magnet:1"}
        ],
    )

    indexers_dir = isolated_data_dir / "indexers"
    indexers_dir.mkdir(exist_ok=True)
    (indexers_dir / "site.yaml").write_text(dedent("""\
        id: x
        name: X Site
        links: ["https://x.test"]
        search:
          paths:
            - { path: /, method: get, response: html }
          rows: { selector: ".row" }
          fields:
            title: { selector: a }
    """))
    client.post("/api/indexers/cardigann/refresh")

    # Patch httpx so the Cardigann executor "succeeds" with one row.
    import httpx

    class FakeResp:
        text = '<div class="row"><a>Mario (USA) — second source</a></div>'
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {}

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, url, params=None): return FakeResp()
        def post(self, url, data=None): return FakeResp()
        def close(self): pass

    monkeypatch.setattr(httpx, "Client", FakeClient)

    rows = client.get("/api/indexers/search?q=mario").json()
    titles = [r["title"] for r in rows]
    assert "Mario (USA)" in titles
    assert "Mario (USA) — second source" in titles
