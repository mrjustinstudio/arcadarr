"""Dat fetcher service + endpoints."""

from __future__ import annotations

from textwrap import dedent

import pytest

from arcadarr.services import dat_fetcher


VALID_DAT = dedent(f"""\
    <?xml version="1.0"?>
    <datafile>
      <header><name>Fetched</name><homepage>https://no-intro.org</homepage></header>
      <game name="X"><rom name="x" size="0" crc="00000001" sha1="{'b' * 40}"/></game>
    </datafile>
    """).encode()


@pytest.fixture
def fake_http(monkeypatch):
    """Patch httpx.Client.stream so the fetcher gets canned bytes."""
    captured = {}

    class FakeStream:
        status_code = 200

        def __init__(self, payload, status=200):
            self._payload = payload
            self.status_code = status

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def iter_bytes(self, chunk):
            yield self._payload

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def stream(self, method, url, headers=None):
            captured["url"] = url
            captured["headers"] = headers or {}
            payload = captured.get("payload", VALID_DAT)
            status = captured.get("status", 200)
            return FakeStream(payload, status=status)

    import httpx
    monkeypatch.setattr(httpx, "Client", FakeClient)
    return captured


# ---------- service ----------


def test_fetcher_writes_into_classification_subfolder(client, fake_http):
    res = client.post(
        "/api/system/dats/sources",
        json={"name": "Test", "url": "https://example/x.dat", "classification": "nointro"},
    )
    assert res.status_code == 201
    summary = dat_fetcher.run_dat_fetcher()
    assert summary["fetched"] == 1
    # File should land in dats/nointro/
    from arcadarr.config import settings
    target = settings.dats_dir / "nointro" / "Test.dat"
    assert target.exists()


def test_fetcher_records_last_status(client, fake_http):
    client.post(
        "/api/system/dats/sources",
        json={"name": "OK", "url": "https://example/x.dat", "classification": "nointro"},
    )
    dat_fetcher.run_dat_fetcher()
    rows = client.get("/api/system/dats/sources").json()
    assert rows[0]["last_status"] == "ok"
    assert rows[0]["last_size_bytes"] > 0


def test_fetcher_handles_http_error(client, fake_http):
    client.post(
        "/api/system/dats/sources",
        json={"name": "Bad", "url": "https://example/missing", "classification": "nointro"},
    )
    fake_http["status"] = 404
    summary = dat_fetcher.run_dat_fetcher()
    assert summary["fetched"] == 0
    assert summary["errors"] == 1
    rows = client.get("/api/system/dats/sources").json()
    assert "404" in rows[0]["last_status"]


def test_fetcher_passes_auth_header(client, fake_http):
    client.post(
        "/api/system/dats/sources",
        json={
            "name": "Authed",
            "url": "https://example/x.dat",
            "classification": "redump",
            "auth_header": "Bearer abc",
        },
    )
    dat_fetcher.run_dat_fetcher()
    assert fake_http["headers"]["Authorization"] == "Bearer abc"


def test_fetcher_skips_disabled_sources(client, fake_http):
    client.post(
        "/api/system/dats/sources",
        json={"name": "Off", "url": "https://example/x.dat", "classification": "nointro",
              "enabled": False},
    )
    summary = dat_fetcher.run_dat_fetcher()
    assert summary["considered"] == 0


def test_fetcher_refreshes_verification_cache(client, fake_http, isolated_data_dir):
    """A successful fetch reloads the dat cache so /api/system/dats
    immediately reflects the new file."""
    client.post(
        "/api/system/dats/sources",
        json={"name": "Cache", "url": "https://example/x.dat", "classification": "nointro"},
    )
    dat_fetcher.run_dat_fetcher()
    rows = client.get("/api/system/dats").json()
    assert any(r["name"] == "Fetched" for r in rows)


# ---------- endpoints ----------


def test_create_source_rejects_bad_classification(client):
    res = client.post(
        "/api/system/dats/sources",
        json={"name": "X", "url": "https://e", "classification": "bogus"},
    )
    assert res.status_code == 400


def test_create_duplicate_name_409(client):
    client.post(
        "/api/system/dats/sources",
        json={"name": "Dup", "url": "https://e", "classification": "nointro"},
    )
    res = client.post(
        "/api/system/dats/sources",
        json={"name": "Dup", "url": "https://e", "classification": "nointro"},
    )
    assert res.status_code == 409


def test_delete_source(client):
    created = client.post(
        "/api/system/dats/sources",
        json={"name": "Gone", "url": "https://e", "classification": "nointro"},
    ).json()
    res = client.delete(f"/api/system/dats/sources/{created['id']}")
    assert res.status_code == 204
    listed = client.get("/api/system/dats/sources").json()
    assert all(s["id"] != created["id"] for s in listed)


def test_run_now_endpoint(client, fake_http):
    client.post(
        "/api/system/dats/sources",
        json={"name": "RunNow", "url": "https://e/x.dat", "classification": "nointro"},
    )
    res = client.post("/api/system/dats/sources/run-now").json()
    assert res["fetched"] == 1


def test_loop_dispatch(client):
    res = client.post("/api/system/loops/dat_fetcher/run").json()
    assert res["ok"] is True


def test_loops_endpoint_includes_dat_fetcher(client):
    rows = client.get("/api/system/loops").json()
    names = {r["name"] for r in rows}
    assert "dat_fetcher" in names
