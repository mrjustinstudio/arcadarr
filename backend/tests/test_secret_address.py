"""A saved key, token or password is never sent to a new address: changing
only a connection's address, with its secret left as the saved one, is
refused by both Save and Test, and the new address is never called."""

from __future__ import annotations

import smtplib

import httpx
import pytest

from arcadarr import runtime_config
from arcadarr.api.settings import MASK, SECRET_KEYS, WRITABLE_KEYS
from arcadarr.services import secret_address
from arcadarr.services.secret_address import same_address

GROUPS = secret_address.groups(WRITABLE_KEYS, SECRET_KEYS)
BY_PREFIX = {g.prefix: g for g in GROUPS}
SAVED_URL = "http://saved.example:8080/app"
# Five kinds of new address.
NEW_URLS = [
    "http://elsewhere.example:8080/app",  # host
    "http://saved.example:9090/app",  # port
    "https://saved.example:8080/app",  # scheme
    "http://saved.example:8080/other",  # path
    "http://someone@saved.example:8080/app",  # login name
]


@pytest.fixture
def calls(monkeypatch):
    """Every request any connection makes (both httpx transports and SMTP)."""
    seen: list[str] = []

    def record(self, request):
        seen.append(str(request.url))
        return httpx.Response(200, json={}, request=request)

    async def record_async(self, request):
        seen.append(str(request.url))
        return httpx.Response(200, json={}, request=request)

    class FakeSMTP:
        def __init__(self, host, port=0, *a, **kw):
            seen.append(f"smtp://{host}:{port}")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def __getattr__(self, name):
            return lambda *a, **kw: (250, b"ok")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", record)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", record_async)
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    return seen


def _address_key(g):
    """The address to change: one that isn't itself a secret (typing a new
    secret is always allowed)."""
    places = [k for k in g.addresses if k.rsplit(".", 1)[-1].endswith(("url", "urls", "host"))]
    return sorted(places, key=lambda k: (k in g.secrets, k))[0]


def _save(g, address_value="saved.example"):
    for k in g.addresses:
        leaf = k.rsplit(".", 1)[-1]
        if leaf.endswith(("url", "urls")):
            runtime_config.set_value(k, SAVED_URL)
        elif leaf.endswith("host"):
            runtime_config.set_value(k, address_value)
        elif leaf.endswith("port"):
            runtime_config.set_value(k, "587")
        else:
            runtime_config.set_value(k, "admin")
    for s in g.secrets:
        if s not in g.addresses:
            runtime_config.set_value(s, "the-saved-secret")


def test_every_connection_with_a_secret_and_an_address_is_guarded():
    expected = {
        "indexers.prowlarr",
        "download_clients.qbittorrent",
        "download_clients.sabnzbd",
        "download_clients.transmission",
        "download_clients.deluge",
        "notifications.smtp",
        "notifications.ntfy",
        "notifications.gotify",
        "notifications.webhook",
        "notifications.apprise",
        "notifications.signal",
        "import_lists.arcadarr",
        "import_lists.custom",
        "security.backup_webhook",
    }
    assert expected <= set(BY_PREFIX)
    # One fixed site, so a password there goes nowhere new.
    assert not {"metadata.screenscraper", "retroachievements", "notifications.telegram"} & set(BY_PREFIX)
    # A Discord webhook URL is the secret itself.
    assert "notifications.discord" not in BY_PREFIX


@pytest.mark.parametrize(
    ("old", "new", "same"),
    [
        ("http://h:80/x", "http://h/x/", True),
        ("https://h/x", "https://h:443/x", True),
        ("http://h/x", "https://h/x", False),
        ("http://h/x", "http://h:81/x", False),
        ("http://h/x", "http://u@h/x", False),
        ("http://h/x", "http://h/y", False),
        ("mail.example", "MAIL.example ", True),
        ("mail.example", "other.example", False),
    ],
)
def test_same_address(old, new, same):
    assert same_address(old, new) is same


@pytest.mark.parametrize("prefix", sorted(BY_PREFIX))
def test_save_refuses_a_new_address_with_the_saved_secret(client, prefix):
    g = BY_PREFIX[prefix]
    _save(g)
    key = _address_key(g)
    new = "other.example" if key.endswith("host") else NEW_URLS[0]
    secret = sorted(g.secrets - g.addresses)[0] if g.secrets - g.addresses else None
    for body in ({key: new}, {key: new, **({secret: MASK} if secret else {})}):
        r = client.put("/api/settings", json={"values": body})
        assert r.status_code == 422, (prefix, body, r.text)
        assert "type its key or password again" in r.json()["detail"]
    assert runtime_config.get_with_fallback(key) == (
        SAVED_URL if key.endswith(("url", "urls")) else "saved.example"
    )


@pytest.mark.parametrize("new", NEW_URLS)
def test_every_kind_of_new_address_is_refused(client, new):
    _save(BY_PREFIX["indexers.prowlarr"])
    r = client.put(
        "/api/settings", json={"values": {"indexers.prowlarr.url": new, "indexers.prowlarr.api_key": MASK}}
    )
    assert r.status_code == 422


def test_the_same_address_written_differently_keeps_the_saved_key(client):
    _save(BY_PREFIX["indexers.prowlarr"])
    r = client.put(
        "/api/settings", json={"values": {"indexers.prowlarr.url": "HTTP://saved.example:8080/app/"}}
    )
    assert r.status_code == 200
    assert runtime_config.get_with_fallback("indexers.prowlarr.api_key") == "the-saved-secret"


def test_a_new_address_with_the_key_typed_again_is_saved(client):
    _save(BY_PREFIX["indexers.prowlarr"])
    r = client.put(
        "/api/settings",
        json={"values": {"indexers.prowlarr.url": NEW_URLS[0], "indexers.prowlarr.api_key": "typed-again"}},
    )
    assert r.status_code == 200
    assert runtime_config.get_with_fallback("indexers.prowlarr.url") == NEW_URLS[0]


def test_a_new_address_with_the_key_cleared_is_saved(client):
    _save(BY_PREFIX["indexers.prowlarr"])
    r = client.put(
        "/api/settings",
        json={"values": {"indexers.prowlarr.url": NEW_URLS[0], "indexers.prowlarr.api_key": ""}},
    )
    assert r.status_code == 200
    assert not runtime_config.get_with_fallback("indexers.prowlarr.api_key")


def test_clearing_the_address_keeps_nothing_going_anywhere(client):
    _save(BY_PREFIX["indexers.prowlarr"])
    assert client.put("/api/settings", json={"values": {"indexers.prowlarr.url": ""}}).status_code == 200


def test_a_first_connection_needs_no_saved_key(client):
    r = client.put("/api/settings", json={"values": {"indexers.prowlarr.url": NEW_URLS[0]}})
    assert r.status_code == 200


@pytest.mark.parametrize(
    ("prefix", "route"),
    [
        ("indexers.prowlarr", "/api/indexers/test/prowlarr"),
        ("download_clients.qbittorrent", "/api/download-clients/test/qbittorrent"),
        ("download_clients.sabnzbd", "/api/download-clients/test/sabnzbd"),
        ("notifications.ntfy", "/api/notifications/test/ntfy"),
        ("notifications.gotify", "/api/notifications/test/gotify"),
        ("notifications.webhook", "/api/notifications/test/webhook"),
        ("notifications.smtp", "/api/notifications/test/smtp"),
        ("import_lists.arcadarr", "/api/lists/sources/arcadarr/test"),
    ],
)
def test_test_never_calls_a_new_address_with_the_saved_secret(client, calls, prefix, route):
    g = BY_PREFIX[prefix]
    _save(g)
    key = _address_key(g)
    new_host = "elsewhere.example"
    new = new_host if key.endswith("host") else NEW_URLS[0]
    values = {key: new, **{s: MASK for s in g.secrets if s != key}}
    r = client.post(route, json={"values": values})
    assert r.status_code == 422, r.text
    assert not [c for c in calls if new_host in c]


def test_test_with_the_key_typed_again_reaches_the_new_address(client, calls):
    _save(BY_PREFIX["indexers.prowlarr"])
    r = client.post(
        "/api/indexers/test/prowlarr",
        json={"values": {"indexers.prowlarr.url": NEW_URLS[0], "indexers.prowlarr.api_key": "typed-again"}},
    )
    assert r.status_code == 200
    assert [c for c in calls if "elsewhere.example" in c]
