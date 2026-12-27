"""Prowlarr client + Cardigann YAML loader (HTTP layer mocked)."""

from __future__ import annotations

from textwrap import dedent

import pytest

from arcadarr import runtime_config
from arcadarr.indexers import categories_for
from arcadarr.indexers.cardigann import (
    CardigannDefinition,
    load_definitions,
    parse_definition,
)
from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer


# ---------- categories_for ----------


def test_categories_for_default():
    cats = categories_for("nes")
    assert 4380 in cats
    assert 4320 in cats


def test_categories_for_handheld():
    cats = categories_for("gba")
    assert 4340 in cats


def test_categories_for_arcade():
    cats = categories_for("arcade")
    assert 4400 in cats


def test_categories_for_ps1():
    cats = categories_for("ps1")
    assert 4450 in cats


def test_categories_for_unknown_falls_back():
    cats = categories_for("zzz-not-a-platform")
    assert 4380 in cats


def test_categories_for_none():
    assert categories_for(None) == [4320, 4380]


# ---------- ProwlarrIndexer ----------


@pytest.fixture
def prowlarr_configured():
    runtime_config.set_value(URL_KEY, "http://prowlarr.test:9696")
    runtime_config.set_value(KEY_KEY, "test-key")


def test_prowlarr_from_config_returns_none_without_creds():
    assert ProwlarrIndexer.from_config() is None


def test_prowlarr_from_config_with_creds(prowlarr_configured):
    p = ProwlarrIndexer.from_config()
    assert p is not None
    assert p.base_url == "http://prowlarr.test:9696"
    assert p.api_key == "test-key"


def test_prowlarr_test_connection_success(prowlarr_configured, monkeypatch):
    p = ProwlarrIndexer.from_config()

    def fake_get(self, path, params=None):
        assert path == "/api/v1/system/status"
        return {"version": "1.20.0"}

    monkeypatch.setattr(ProwlarrIndexer, "_get", fake_get)
    ok, msg = p.test_connection()
    assert ok is True
    assert "1.20.0" in msg


def test_prowlarr_test_connection_failure(prowlarr_configured, monkeypatch):
    import httpx

    p = ProwlarrIndexer.from_config()

    def fake_get(self, path, params=None):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(ProwlarrIndexer, "_get", fake_get)
    ok, msg = p.test_connection()
    assert ok is False
    assert "Network error" in msg


def test_prowlarr_search_normalizes_releases(prowlarr_configured, monkeypatch):
    p = ProwlarrIndexer.from_config()

    captured = {}

    def fake_get(self, path, params=None):
        captured["path"] = path
        captured["params"] = params
        return [
            {
                "title": "Super Mario 64 (USA).z64",
                "downloadUrl": "magnet:?xt=urn:btih:abc",
                "infoHash": "abc123",
                "size": 8 * 1024 * 1024,
                "seeders": 42,
                "indexer": "test-indexer",
                "publishDate": "2024-01-01T00:00:00Z",
                "categories": [{"id": 4380}, {"id": 4320}],
            },
        ]

    monkeypatch.setattr(ProwlarrIndexer, "_get", fake_get)
    releases = p.search("mario", categories=[4380, 4320])
    assert captured["path"] == "/api/v1/search"
    assert captured["params"]["query"] == "mario"
    assert captured["params"]["categories"] == "4380,4320"
    assert len(releases) == 1
    r = releases[0]
    assert r.title.startswith("Super Mario 64")
    assert r.info_hash == "abc123"
    assert r.size_bytes == 8 * 1024 * 1024
    assert 4380 in r.categories


def test_prowlarr_search_handles_empty(prowlarr_configured, monkeypatch):
    monkeypatch.setattr(ProwlarrIndexer, "_get", lambda *_a, **_k: [])
    p = ProwlarrIndexer.from_config()
    assert p.search("nothing") == []


# ---------- Cardigann ----------


SAMPLE_YAML = dedent("""\
    id: example
    name: Example Site
    links:
      - https://example.com
    search:
      paths:
        - path: /search
          method: get
          response: html
      inputs:
        q: "{{.Keywords}}"
      rows:
        selector: "table tr.row"
      fields:
        title:
          selector: "a.title"
        download:
          selector: "a.download"
          attribute: href
        size:
          selector: "td.size"
        seeders:
          selector: "td.seeders"
""")


def test_parse_definition_extracts_basics():
    d = parse_definition(SAMPLE_YAML)
    assert d.id == "example"
    assert d.name == "Example Site"
    assert d.base_url == "https://example.com"


def test_parse_definition_rejects_missing_keys():
    bad = "id: x\nname: y\n"
    with pytest.raises(ValueError):
        parse_definition(bad)


def test_parse_definition_requires_title_field():
    no_title = dedent("""\
        id: x
        name: y
        links: ["https://x.test"]
        search:
          paths: [{ path: /, method: get }]
          fields:
            other: { selector: x }
    """)
    with pytest.raises(ValueError):
        parse_definition(no_title)


def test_load_definitions_skips_invalid(tmp_path):
    (tmp_path / "good.yaml").write_text(SAMPLE_YAML)
    (tmp_path / "bad.yaml").write_text("not a definition: just text")
    res = load_definitions(tmp_path)
    assert len(res.definitions) == 1
    assert len(res.errors) == 1


def test_load_definitions_skips_non_yaml(tmp_path):
    (tmp_path / "good.yaml").write_text(SAMPLE_YAML)
    (tmp_path / "readme.md").write_text("# notes")
    res = load_definitions(tmp_path)
    assert len(res.definitions) == 1


def test_cardigann_html_search_parses_rows(monkeypatch):
    """Mock httpx responses end-to-end through the HTML executor."""
    import httpx

    html = """
    <table>
      <tr class="row">
        <td><a class="title" href="/x">Game (USA)</a></td>
        <td><a class="download" href="magnet:abc"></a></td>
        <td class="size">8 MB</td>
        <td class="seeders">42</td>
      </tr>
      <tr class="row">
        <td><a class="title" href="/y">Game (Europe)</a></td>
        <td><a class="download" href="magnet:def"></a></td>
        <td class="size">8 MB</td>
        <td class="seeders">15</td>
      </tr>
    </table>
    """

    class FakeResp:
        text = html
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {}

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, url, params=None): return FakeResp()
        def post(self, url, data=None): return FakeResp()
        def close(self): pass

    monkeypatch.setattr(httpx, "Client", FakeClient)

    d = parse_definition(SAMPLE_YAML)
    releases = d.search("Game")
    assert len(releases) == 2
    titles = {r.title for r in releases}
    assert titles == {"Game (USA)", "Game (Europe)"}
    sizes = {r.size_bytes for r in releases}
    assert sizes == {8 * 1024 * 1024}


JSON_YAML = dedent("""\
    id: jsonsite
    name: JSON Site
    links:
      - https://json.test
    search:
      paths:
        - path: /api/q
          method: get
          response: json
      inputs:
        q: "{{.Keywords}}"
      rows:
        selector: "data.items"
      fields:
        title: { selector: name }
        download: { selector: link }
        size: { selector: size }
        seeders: { selector: seeders }
        info_hash: { selector: info_hash }
""")


def test_cardigann_json_search(monkeypatch):
    import httpx

    payload = {
        "data": {
            "items": [
                {"name": "Mario (USA)", "link": "magnet:abc", "size": 1048576, "seeders": 5,
                 "info_hash": "abc"},
                {"name": "Mario (Europe)", "link": "magnet:def", "size": 1048576, "seeders": 9,
                 "info_hash": "def"},
            ]
        }
    }

    class FakeResp:
        text = ""
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return payload

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, url, params=None): return FakeResp()
        def post(self, url, data=None): return FakeResp()
        def close(self): pass

    monkeypatch.setattr(httpx, "Client", FakeClient)

    d = parse_definition(JSON_YAML)
    releases = d.search("Mario")
    assert len(releases) == 2
    assert releases[0].title == "Mario (USA)"
    assert releases[0].size_bytes == 1048576


# ---------- size coercion (used by Cardigann) ----------


def test_cardigann_size_unit_parsing(monkeypatch):
    """Different size formats should round-trip via _coerce_int."""
    from arcadarr.indexers.cardigann import _coerce_int

    assert _coerce_int("8 MB") == 8 * 1024 * 1024
    assert _coerce_int("4.0 GB") == 4 * 1024 * 1024 * 1024
    assert _coerce_int("512KB") == 512 * 1024
    assert _coerce_int(1024) == 1024
    assert _coerce_int(None) == 0
