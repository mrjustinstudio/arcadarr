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


@pytest.mark.parametrize(
    ("url", "header"),
    [("http://[::1", None), ("http://example.test/a.dat", "é"), ("http://a b/x", None), ("0", None)],
)
def test_a_dat_source_that_cant_be_sent_is_an_error_not_a_500(client, no_network, url, header):
    r = client.post(
        "/api/system/dats/sources",
        json={"name": "odd", "url": url, "auth_header": header, "classification": "nointro"},
    )
    assert r.status_code == 201
    r = client.post("/api/system/dats/sources/run-now")
    assert r.status_code == 200
    assert r.json()["errors"] == 1


@pytest.mark.parametrize("url", ["http://[::1", "http://a b", "0"])
def test_a_registry_address_that_cant_be_sent_is_a_502_in_words(client, no_network, url):
    assert client.put("/api/federation/registry-url", json={"url": url}).status_code == 200
    r = client.get("/api/federation/indexers")
    assert r.status_code == 502
    assert r.json()["detail"].startswith("Could not reach ")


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
