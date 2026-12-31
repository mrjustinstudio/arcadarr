"""Covers through Arcadarr (services/cover_proxy.py, GET /api/covers), one
test or more for each rule there. Fake sites and fake name lookups only:
nothing here leaves this machine. From Arcadarr's (f9c2b68), plus NAT64 and
the game-cover redirect."""

from __future__ import annotations

import asyncio
import ipaddress
import socket

import httpx
import pytest
from fastapi.testclient import TestClient

from arcadarr import users
from arcadarr.main import create_app
from arcadarr.services import cover_proxy

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 100
JPEG = b"\xff\xd8\xff\xe0" + b"x" * 100
AVIF = b"\x00\x00\x00\x1cftypavif" + b"x" * 100
PUBLIC = "93.184.215.14"  # a public address (made-up use)
SITE = "covers.example.org"


@pytest.fixture(autouse=True)
def _reset():
    cover_proxy.clear_cache()
    yield
    cover_proxy.clear_cache()


def _app():
    return TestClient(create_app())


def _names(monkeypatch, table: dict[str, list[str]]):
    """Name lookups answer from `table` (and an address written as numbers is
    itself); anything else doesn't resolve. Counts the lookups."""
    looked = []
    real = socket.getaddrinfo
    # The lookup is the process's own, so the database driver uses this fake
    # too: its host (Postgres's, in the CI job) goes to the real one.
    from sqlalchemy.engine import make_url

    from arcadarr.config import settings

    db_host = make_url(settings.database_url).host if settings.database_url else None

    def fake(host, port, *a, **kw):
        if db_host and host == db_host:
            return real(host, port, *a, **kw)
        looked.append(host)
        try:
            ips = [str(ipaddress.ip_address(host))]
        except ValueError:
            if host not in table:
                raise socket.gaierror("no such name") from None
            ips = table[host]
        fam = lambda ip: socket.AF_INET6 if ":" in ip else socket.AF_INET  # noqa: E731
        return [(fam(ip), socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]

    monkeypatch.setattr(cover_proxy.socket, "getaddrinfo", fake)
    return looked


def _site(monkeypatch, handler):
    calls = []

    async def wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        answer = handler(request)
        return await answer if asyncio.iscoroutine(answer) else answer

    real = httpx.AsyncClient

    def client(*a, **kw):
        kw["transport"] = httpx.MockTransport(wrapped)
        return real(*a, **kw)

    monkeypatch.setattr(cover_proxy.httpx, "AsyncClient", client)
    return calls


def _png(request):
    return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})


def _get(c, url, **kw):
    return c.get("/api/covers", params={"url": url}, **kw)


# ---- what comes back -------------------------------------------------------------


def test_a_cover_comes_through_arcadarr(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    _site(monkeypatch, _png)
    with _app() as c:
        r = _get(c, f"https://{SITE}/b/1-M.jpg?x=1")
    assert r.status_code == 200
    assert r.content == PNG and r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in r.headers["content-security-policy"]
    assert "default-src 'none'" in r.headers["content-security-policy"]


def test_a_second_look_comes_from_the_cache(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    calls = _site(monkeypatch, _png)
    with _app() as c:
        for _ in range(3):
            assert _get(c, f"http://{SITE}/1.png").status_code == 200
    assert len(calls) == 1


def test_under_a_url_base_too(monkeypatch):
    from arcadarr import url_base
    from arcadarr.config import settings

    monkeypatch.setattr(settings, "url_base", "/arcadarr")
    monkeypatch.setattr(url_base, "ACTIVE", url_base.ACTIVE)
    _names(monkeypatch, {SITE: [PUBLIC]})
    _site(monkeypatch, _png)
    with _app() as c:
        r = c.get("/arcadarr/api/covers", params={"url": f"https://{SITE}/1.png"})
    assert r.status_code == 200 and r.content == PNG


# ---- rule 1: signed in, GET, http(s) on the usual ports, no name or password -----


def test_signed_out_gets_nothing_and_only_get_is_allowed(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    calls = _site(monkeypatch, _png)
    from arcadarr import security

    security.set_password("correctpassword")
    security.set_auth_required(True)
    try:
        with _app() as c:
            assert _get(c, f"https://{SITE}/1.jpg").status_code == 401
    finally:
        security.set_auth_required(False)
    assert calls == []
    assert users.allowed(users.USER, "GET", "/api/covers")
    assert not users.allowed(users.USER, "POST", "/api/covers")
    with _app() as c:
        r = c.post("/api/covers", params={"url": f"https://{SITE}/1.jpg"})
        assert r.status_code == 405
    assert calls == []


@pytest.mark.parametrize(
    "url",
    [
        "ftp://covers.example.org/1.png",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "https://name:secret@covers.example.org/1.png",
        "https://name@covers.example.org/1.png",
        "https://covers.example.org:22/1.png",
        "https://covers.example.org:9696/api",
        "http://covers.example.org:443/1.png",
        "not a web address",
    ],
)
def test_only_web_addresses_are_fetched(monkeypatch, url):
    looked = _names(monkeypatch, {SITE: [PUBLIC]})
    calls = _site(monkeypatch, _png)
    with _app() as c:
        r = _get(c, url)
    assert r.status_code == 400
    assert r.json()["detail"] == "No picture."
    assert calls == [] and looked == []


# ---- rule 2: public addresses only, looked up once, connected to as checked ------


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.0.0.5",
        "192.168.1.10",
        "172.16.0.2",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "::1",
        "fe80::1",
        "fd00::5",
        "::ffff:192.168.1.10",
        "::ffff:127.0.0.1",
        "2002:c0a8:010a::1",
        "224.0.0.1",
        # IPv4 inside the other IPv6 forms, and site-local (from Requestarr).
        "::7f00:1",
        "::ffff:0:7f00:1",
        "::ffff:0:c0a8:10a",
        "fec0::1",
    ],
)
def test_a_name_that_points_at_home_is_refused(monkeypatch, ip):
    _names(monkeypatch, {"nas.example.org": [ip]})
    calls = _site(monkeypatch, _png)
    with _app() as c:
        r = _get(c, "http://nas.example.org/1.png")
    assert r.status_code == 400 and r.json()["detail"] == "No picture."
    assert calls == []


def test_a_name_with_one_private_address_is_refused(monkeypatch):
    _names(monkeypatch, {"mixed.example.org": [PUBLIC, "192.168.1.10"]})
    calls = _site(monkeypatch, _png)
    with _app() as c:
        assert _get(c, "http://mixed.example.org/1.png").status_code == 400
    assert calls == []


def test_an_address_written_as_numbers_is_checked_too(monkeypatch):
    _names(monkeypatch, {})
    calls = _site(monkeypatch, _png)
    with _app() as c:
        assert _get(c, "http://127.0.0.1:8080/x.png").status_code == 400
        assert _get(c, "http://[::1]/x.png").status_code == 400
        assert _get(c, "http://[::ffff:10.0.0.1]/x.png").status_code == 400
    assert calls == []


def test_it_connects_to_the_address_it_checked(monkeypatch):
    looked = _names(monkeypatch, {SITE: [PUBLIC]})
    calls = _site(monkeypatch, _png)
    with _app() as c:
        assert _get(c, f"https://{SITE}/b/1.jpg?x=1").status_code == 200
    assert looked == [SITE]  # once
    sent = calls[0]
    assert sent.url.host == PUBLIC and sent.url.path == "/b/1.jpg" and sent.url.query == b"x=1"
    assert sent.headers["host"] == SITE
    assert sent.extensions["sni_hostname"] == SITE


def test_a_private_address_an_admin_saved_is_allowed(monkeypatch):
    _names(monkeypatch, {"books.lan": ["192.168.1.20"]})
    calls = _site(monkeypatch, _png)
    kind, data = asyncio.run(cover_proxy.fetch("http://books.lan:8080/c.png", allow={("books.lan", 8080)}))
    assert kind == "image/png" and calls[0].url.host == "192.168.1.20"
    # Only exactly that host and port.
    cover_proxy.clear_cache()
    for url in ("http://books.lan/c.png", "http://other.lan:8080/c.png"):
        with pytest.raises((cover_proxy.CoverRefused, cover_proxy.CoverUnavailable)):
            asyncio.run(cover_proxy.fetch(url, allow={("books.lan", 8080)}))


# ---- rule 3: at most three redirects, each checked again -------------------------


def test_a_redirect_to_this_machine_is_refused(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    calls = _site(
        monkeypatch, lambda r: httpx.Response(302, headers={"location": "http://127.0.0.1/secret.png"})
    )
    with _app() as c:
        assert _get(c, f"https://{SITE}/1.png").status_code == 400
    assert len(calls) == 1


def test_a_redirect_to_a_name_at_home_is_refused(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC], "nas.example.org": ["192.168.1.10"]})
    calls = _site(
        monkeypatch, lambda r: httpx.Response(302, headers={"location": "http://nas.example.org/x.png"})
    )
    with _app() as c:
        assert _get(c, f"https://{SITE}/1.png").status_code == 400
    assert len(calls) == 1


def test_a_redirect_to_another_public_site_is_followed(monkeypatch):
    _names(monkeypatch, {"a.example.org": [PUBLIC], "b.example.org": ["93.184.215.15"]})

    def handler(request):
        if request.headers["host"] == "a.example.org":
            return httpx.Response(301, headers={"location": "https://b.example.org/real.png"})
        return _png(request)

    calls = _site(monkeypatch, handler)
    with _app() as c:
        assert _get(c, "https://a.example.org/1.png").content == PNG
    assert [r.headers["host"] for r in calls] == ["a.example.org", "b.example.org"]


def test_endless_redirects_stop(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    calls = _site(monkeypatch, lambda r: httpx.Response(302, headers={"location": "/again"}))
    with _app() as c:
        assert _get(c, f"https://{SITE}/1.png").status_code == 502
    assert len(calls) == cover_proxy.MAX_REDIRECTS + 1


# ---- rule 4: nothing of Arcadarr's goes along --------------------------------------


def test_no_cookies_or_keys_go_along(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC], "b.example.org": ["93.184.215.15"]})

    def handler(request):
        if request.headers["host"] == SITE:
            return httpx.Response(
                302, headers={"location": "https://b.example.org/2.png", "set-cookie": "s=1"}
            )
        return _png(request)

    calls = _site(monkeypatch, handler)
    with _app() as c:
        c.cookies.set("arcadarr_session", "secret-session")
        r = _get(c, f"https://{SITE}/1.png", headers={"X-Api-Key": "k" * 32, "Authorization": "Bearer t"})
    assert r.status_code == 200
    for sent in calls:
        names = {k.lower() for k in sent.headers}
        assert not names & {"cookie", "authorization", "x-api-key"}
        assert sent.headers["user-agent"] == cover_proxy.USER_AGENT


# ---- rule 5: a picture by its bytes, never SVG -------------------------------------


@pytest.mark.parametrize(
    ("body", "kind"),
    [
        (PNG, "image/png"),
        (JPEG, "image/jpeg"),
        (AVIF, "image/avif"),
        (b"GIF89a" + b"x" * 20, "image/gif"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"x" * 20, "image/webp"),
    ],
)
def test_the_kind_comes_from_the_bytes_not_the_label(monkeypatch, body, kind):
    _names(monkeypatch, {SITE: [PUBLIC]})
    _site(monkeypatch, lambda r: httpx.Response(200, content=body, headers={"content-type": "text/html"}))
    with _app() as c:
        r = _get(c, f"https://{SITE}/1")
    assert r.status_code == 200 and r.headers["content-type"] == kind


@pytest.mark.parametrize(
    "body",
    [
        b"<script>alert(1)</script>",
        b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        b"<?xml version='1.0'?><svg/>",
        b"",
    ],
)
def test_anything_else_is_refused_whatever_its_label(monkeypatch, body):
    _names(monkeypatch, {SITE: [PUBLIC]})
    _site(monkeypatch, lambda r: httpx.Response(200, content=body, headers={"content-type": "image/png"}))
    with _app() as c:
        r = _get(c, f"https://{SITE}/1.png")
    assert r.status_code == 502 and r.json()["detail"] == "No picture."


# ---- rule 6: 10 MB, stopped while reading; time; at once; cache size --------------


def test_a_huge_picture_stops_while_reading(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    monkeypatch.setattr(cover_proxy, "MAX_BYTES", 1000)
    sent = []

    async def endless():
        yield PNG
        while True:
            sent.append(1)
            yield b"x" * 400

    _site(
        monkeypatch, lambda r: httpx.Response(200, content=endless(), headers={"content-type": "image/png"})
    )
    with _app() as c:
        assert _get(c, f"https://{SITE}/1.png").status_code == 502
    assert len(sent) <= 4


def test_a_size_said_up_front_is_refused_before_reading(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    _site(
        monkeypatch,
        lambda r: httpx.Response(200, content=PNG, headers={"content-length": str(11 * 1024 * 1024)}),
    )
    with _app() as c:
        assert _get(c, f"https://{SITE}/1.png").status_code == 502


def test_ten_megabytes_is_the_limit():
    assert cover_proxy.MAX_BYTES == 10 * 1024 * 1024


def test_a_slow_site_stops_at_the_time_limit(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    monkeypatch.setattr(cover_proxy, "TOTAL_SECONDS", 0.3)

    async def slow(request):
        await asyncio.sleep(5)
        return _png(request)

    _site(monkeypatch, slow)
    with _app() as c:
        assert _get(c, f"https://{SITE}/1.png").status_code == 502


def test_only_a_few_at_once(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    monkeypatch.setattr(cover_proxy, "AT_ONCE", 2)
    now = [0, 0]

    async def handler(request):
        now[0] += 1
        now[1] = max(now[1], now[0])
        await asyncio.sleep(0.05)
        now[0] -= 1
        return _png(request)

    _site(monkeypatch, handler)

    async def many():
        await asyncio.gather(*(cover_proxy.fetch(f"https://{SITE}/{i}.png") for i in range(6)))

    asyncio.run(many())
    assert now[1] == 2


def test_the_cache_stays_within_its_size(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    monkeypatch.setattr(cover_proxy, "CACHE_BYTES", 8 * len(PNG) * 3)
    _site(monkeypatch, _png)

    async def many():
        for i in range(40):
            await cover_proxy.fetch(f"https://{SITE}/{i}.png")

    asyncio.run(many())
    assert cover_proxy._cache_size <= cover_proxy.CACHE_BYTES
    assert 0 < len(cover_proxy._cache) < 40


# ---- rule 8: nothing about what's at an address -----------------------------------


def test_every_failure_says_the_same(monkeypatch):
    _names(monkeypatch, {SITE: [PUBLIC]})
    _site(monkeypatch, lambda r: httpx.Response(404, text="secret admin page"))
    with _app() as c:
        a = _get(c, f"https://{SITE}/1.jpg")
        b = _get(c, "https://nowhere.example.org/1.jpg")
        d = _get(c, "http://127.0.0.1/1.jpg")
    assert {a.json()["detail"], b.json()["detail"], d.json()["detail"]} == {"No picture."}
    assert "secret" not in a.text


def test_the_pages_load_pictures_only_from_arcadarr():
    with _app() as c:
        policy = c.get("/api/system/health").headers["content-security-policy"]
    img = next(d for d in policy.split("; ") if d.startswith("img-src"))
    assert img == "img-src 'self' data: blob:"


def test_a_nat64_address_is_judged_by_the_address_inside():
    # 64:ff9b::7f00:1 is 127.0.0.1 through a NAT64 gateway; Python calls it global.
    assert ipaddress.ip_address("64:ff9b::7f00:1").is_global
    for inside in ("127.0.0.1", "10.0.0.5", "192.168.1.20", "169.254.169.254"):
        wrapped = ipaddress.IPv6Address(
            int(ipaddress.ip_address("64:ff9b::")) | int(ipaddress.ip_address(inside))
        )
        assert not cover_proxy._is_public(wrapped), inside
    public = ipaddress.IPv6Address(int(ipaddress.ip_address("64:ff9b::")) | int(ipaddress.ip_address(PUBLIC)))
    assert cover_proxy._is_public(public)


def test_a_name_that_points_at_home_through_nat64_is_refused(monkeypatch):
    _names(monkeypatch, {SITE: ["64:ff9b::7f00:1"]})
    calls = _site(monkeypatch, _png)
    with _app() as c:
        assert _get(c, f"https://{SITE}/1.png").status_code == 400
    assert calls == []


def test_a_game_cover_not_saved_yet_goes_through_the_proxy(session, sample_game):
    sample_game.cover_url = "https://covers.example.org/a b.jpg?x=1&y=2"
    session.commit()
    with _app() as c:
        r = c.get(f"/api/games/{sample_game.id}/cover", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == (
        "/api/covers?url=https%3A%2F%2Fcovers.example.org%2Fa%20b.jpg%3Fx%3D1%26y%3D2"
    )


@pytest.mark.parametrize("ip", ["64:ff9b::5db8:d70e", "::ffff:0:5db8:d70e"])
def test_a_public_address_inside_ipv6_is_fetched(monkeypatch, ip):
    _names(monkeypatch, {SITE: [ip]})  # 93.184.215.14 inside
    calls = _site(monkeypatch, _png)
    with _app() as c:
        assert _get(c, f"https://{SITE}/1.png").status_code == 200
    assert calls[0].url.host == ip


@pytest.mark.parametrize(
    ("name", "written"),
    [
        ("bücher.example", "xn--bcher-kva.example"),
        # As browsers write it (IDNA 2008), not strasse.de, another site.
        ("straße.de", "xn--strae-oqa.de"),
    ],
)
def test_a_name_beyond_ascii_goes_in_its_ascii_form(monkeypatch, name, written):
    # The Host header and TLS take ASCII only.
    _names(monkeypatch, {written: [PUBLIC]})
    calls = _site(monkeypatch, _png)
    with _app() as c:
        assert _get(c, f"https://{name}/1.png").status_code == 200
    assert calls[0].headers["host"] == written


@pytest.mark.parametrize(
    "url",
    [
        "https://a..b/1.png",
        "https://" + "a" * 70 + ".example/1.png",
        "https://\u2603.example/1.png",
        # Control characters can't be sent.
        "https://covers.example.org/a\x01b.png",
        "https://covers.example.org/a\tb.png",
        "https://covers.example.org/a\x7fb.png",
    ],
)
def test_an_address_that_cant_be_sent_is_refused(monkeypatch, url):
    _names(monkeypatch, {SITE: [PUBLIC]})
    calls = _site(monkeypatch, _png)
    with _app() as c:
        r = _get(c, url)
    assert r.status_code == 400 and r.json()["detail"] == "No picture."
    assert calls == []


def test_a_redirect_to_an_address_that_cant_be_sent_is_no_picture(monkeypatch):
    # httpx itself turns it down (a broken answer from the site): never a 500.
    _names(monkeypatch, {SITE: [PUBLIC]})

    def handler(request):
        return httpx.Response(302, headers={"location": "/a\x01b.png"})

    calls = _site(monkeypatch, handler)
    with _app() as c:
        r = _get(c, f"https://{SITE}/1.png")
    assert r.status_code == 502 and r.json()["detail"] == "No picture."
    assert len(calls) == 1
