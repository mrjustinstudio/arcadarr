"""An address or header someone typed that httpx can't send is an answer in
words, not a 500 (Schemathesis, Dec 30: a dat source, the indexer registry)."""

from __future__ import annotations

import httpx
import pytest


@pytest.fixture
def no_network(monkeypatch):
    def refuse(self, request):
        raise httpx.ConnectError("no network in tests")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse)


ODD = [
    ("http://[::1", None),
    ("http://example.test/a.dat", "é"),
    ("http://a b/x", None),
    ("0", None),
    ("\x04Ui", None),
    ("ftp://example.test/a.dat", None),
    ("http://example.test/a.dat", "a\r\nb"),
]


@pytest.mark.parametrize(("url", "header"), ODD)
def test_a_dat_source_that_cant_be_sent_is_refused_when_saved(client, url, header):
    r = client.post(
        "/api/system/dats/sources",
        json={"name": "odd", "url": url, "auth_header": header, "classification": "nointro"},
    )
    assert r.status_code == 400, r.text
    assert client.get("/api/system/dats/sources").json() == []


def _saved_source(name, url, header=None):
    """A source saved before these checks (an older version wrote it)."""
    from arcadarr.db import SessionLocal
    from arcadarr.models import DatSource

    with SessionLocal() as s:
        s.add(DatSource(name=name, url=url, auth_header=header, classification="nointro"))
        s.commit()


@pytest.mark.parametrize(("url", "header"), ODD)
def test_an_old_saved_source_that_cant_be_sent_is_an_error_not_a_500(client, no_network, url, header):
    _saved_source("odd", url, header)
    r = client.post("/api/system/dats/sources/run-now")
    assert r.status_code == 200
    assert r.json()["errors"] == 1


@pytest.mark.parametrize("name", ["a" * 65, "\U0001d538" * 64])  # 64 four-byte letters: 256 bytes
def test_a_dat_source_name_too_long_for_a_file_is_refused(client, name):
    r = client.post(
        "/api/system/dats/sources",
        json={"name": name, "url": "https://example.test/a.dat", "classification": "nointro"},
    )
    assert r.status_code in (400, 422), r.text


def test_one_bad_source_fails_alone(client, monkeypatch):
    """A long saved name (Errno 36 on Linux) or any surprise in one source
    doesn't stop the others."""
    from arcadarr.services import dat_fetcher

    from arcadarr.services.backup import external_database

    # SQLite kept any length an older version saved; Postgres never held more
    # than the column's 64.
    long_name = "a" * (64 if external_database() else 300)
    _saved_source(long_name, "https://example.test/a.dat")
    _saved_source("fine", "https://example.test/b.dat")
    _saved_source("boom", "https://example.test/c.dat")
    seen = []

    def fake(source):
        seen.append(source.name)
        if source.name == "boom":
            raise RuntimeError("surprise")
        if len(source.name) > 64:
            raise OSError(36, "File name too long")
        return {"ok": False, "status": "HTTP 404"}

    monkeypatch.setattr(dat_fetcher, "fetch_one", fake)
    r = client.post("/api/system/dats/sources/run-now")
    assert r.status_code == 200 and r.json()["errors"] == 3
    assert sorted(seen) == sorted([long_name, "fine", "boom"])


def test_a_long_saved_name_makes_a_short_file_name():
    from arcadarr.services import dat_fetcher

    assert len(dat_fetcher._safe_filename("a" * 1000).encode()) <= 130


@pytest.mark.parametrize("url", ["http://[::1", "http://a b", "0", "\x04Ui", "ftp://x"])
def test_a_registry_address_that_cant_be_sent_is_refused_when_saved(client, url):
    r = client.put("/api/federation/registry-url", json={"url": url})
    assert r.status_code == 400, r.text
    assert client.put("/api/federation/registry-url", json={"url": ""}).status_code == 200


@pytest.mark.parametrize("url", ["http://[::1", "\x04Ui", "0"])
def test_a_saved_registry_address_that_cant_be_used_is_a_setting_to_fix(client, url):
    from arcadarr import runtime_config
    from arcadarr.services import federation

    runtime_config.set_value(federation.REGISTRY_URL_KEY, url)
    r = client.get("/api/federation/indexers")
    assert r.status_code == 409
    assert "Settings > Indexers" in r.json()["detail"]


def test_a_registry_that_doesnt_answer_is_still_a_502(client, no_network):
    assert (
        client.put("/api/federation/registry-url", json={"url": "https://example.test/r.json"}).status_code
        == 200
    )
    r = client.get("/api/federation/indexers")
    assert r.status_code == 502 and r.json()["detail"].startswith("Could not reach ")


@pytest.mark.parametrize("name", ["a" * 300 + ".dat", "日" * 90 + ".dat"])  # 274 bytes
def test_a_dat_upload_with_a_name_no_file_can_have_is_refused(client, name):
    r = client.post("/api/system/dats/upload", files={"file": (name, b"<datafile/>", "text/xml")})
    assert r.status_code == 400, r.text


def test_reach_has_words_for_what_httpx_doesnt_cover():
    from arcadarr.services import reach

    assert httpx.InvalidURL in reach.SEND_ERRORS and UnicodeError in reach.SEND_ERRORS
    assert "web address" in reach.why(httpx.InvalidURL("x"))
    assert "character" in reach.why(UnicodeEncodeError("ascii", "é", 0, 1, "x"))


def test_every_send_catches_the_full_list():
    """No `except httpx.HTTPError` left around a send (the cover proxy reads
    its picture's bytes there, after the send, and catches InvalidURL itself)."""
    from pathlib import Path

    import arcadarr

    root = Path(arcadarr.__file__).parent
    left = [
        f"{p.relative_to(root)}:{n}"
        for p in root.rglob("*.py")
        if p.name not in {"cover_proxy.py", "reach.py"}
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if "except httpx.HTTPError" in line or "except (httpx.HTTPError" in line
    ]
    assert left == []


def test_a_companion_for_another_games_copy_is_404(client):
    game = client.post("/api/games", json={"title": "Odd", "platform_slug": "snes"}).json()["id"]
    r = client.post(
        f"/api/games/{game}/companions?kind=save&edition_id=0",
        files={"file": ("a.srm", b"save", "application/octet-stream")},
    )
    assert r.status_code == 404
    r = client.post(
        f"/api/games/{game}/companions?kind=save",
        files={"file": ("a.srm", b"save", "application/octet-stream")},
    )
    assert r.status_code == 201
