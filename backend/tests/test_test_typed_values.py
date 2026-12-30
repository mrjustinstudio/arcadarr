"""Test buttons check what is typed in the form, before it's saved
(DESIGN-RULES A4.4). Nothing is written by a Test."""

from __future__ import annotations

import pytest

from arcadarr import runtime_config
from arcadarr.indexers.prowlarr import ProwlarrIndexer

URL = "indexers.prowlarr.url"
KEY = "indexers.prowlarr.api_key"


@pytest.fixture
def seen(monkeypatch):
    calls = []

    def fake_test(self):
        calls.append((self.base_url, self.api_key))
        return True, "ok"

    monkeypatch.setattr(ProwlarrIndexer, "test_connection", fake_test)
    return calls


def test_override_reads_in_place_of_saved_values():
    runtime_config.set_value(URL, "http://saved:9696")
    with runtime_config.overriding({URL: "http://typed:9696"}):
        assert runtime_config.get_with_fallback(URL) == "http://typed:9696"
    assert runtime_config.get_with_fallback(URL) == "http://saved:9696"


def test_a_cleared_field_reads_as_not_set():
    runtime_config.set_value(URL, "http://saved:9696")
    with runtime_config.overriding({URL: ""}):
        assert not runtime_config.get_with_fallback(URL)


def test_typed_values_are_coerced_like_saved_ones():
    # ``port`` is an int in the environment settings, so text becomes an int.
    with runtime_config.overriding({"port": "6600"}):
        assert runtime_config.get_with_fallback("port") == 6600


def test_prowlarr_test_uses_the_typed_url_and_key(client, seen):
    runtime_config.set_value(URL, "http://saved:9696")
    runtime_config.set_value(KEY, "saved-key")
    res = client.post(
        "/api/indexers/test/prowlarr", json={"values": {URL: "http://typed:9696", KEY: "typed-key"}}
    )
    assert res.json()["ok"] is True
    assert seen == [("http://typed:9696", "typed-key")]
    # Nothing was saved.
    assert runtime_config.get_with_fallback(URL) == "http://saved:9696"
    assert runtime_config.get_with_fallback(KEY) == "saved-key"


def test_an_untouched_secret_uses_the_saved_one(client, seen):
    # Only at the saved address: a new one with the mask is refused
    # (test_secret_address.py).
    runtime_config.set_value(URL, "http://saved:9696")
    runtime_config.set_value(KEY, "saved-key")
    client.post("/api/indexers/test/prowlarr", json={"values": {URL: "http://saved:9696/", KEY: "***"}})
    assert seen == [("http://saved:9696", "saved-key")]


def test_no_body_still_tests_the_saved_values(client, seen):
    runtime_config.set_value(URL, "http://saved:9696")
    runtime_config.set_value(KEY, "saved-key")
    client.post("/api/indexers/test/prowlarr")
    assert seen == [("http://saved:9696", "saved-key")]


def test_typed_but_empty_says_not_configured(client, seen):
    runtime_config.set_value(URL, "http://saved:9696")
    runtime_config.set_value(KEY, "saved-key")
    res = client.post("/api/indexers/test/prowlarr", json={"values": {KEY: ""}})
    assert res.json()["ok"] is False
    assert seen == []


def test_unknown_keys_are_refused(client, seen):
    res = client.post("/api/indexers/test/prowlarr", json={"values": {"security.password_hash": "x"}})
    assert res.status_code == 400
    assert seen == []


@pytest.mark.parametrize(
    ("url", "module", "attr"),
    [
        ("/api/download-clients/test/qbittorrent", "arcadarr.download", "CLIENTS"),
        ("/api/notifications/test/discord", "arcadarr.notifications", "CHANNELS"),
    ],
)
def test_clients_and_channels_build_from_typed_values(client, monkeypatch, url, module, attr):
    import importlib

    from arcadarr.api import settings as settings_api

    registry = getattr(importlib.import_module(module), attr)
    name = url.rsplit("/", 1)[1]
    cls = registry[name]
    seen = []

    class Probe:
        def test_connection(self):
            return True, "ok"

        test = test_connection

    def from_config():
        seen.append(
            {k: runtime_config.get_with_fallback(k) for k in settings_api.WRITABLE_KEYS if f".{name}." in k}
        )
        return Probe()

    monkeypatch.setattr(cls, "from_config", staticmethod(from_config))
    key = next(k for k in sorted(settings_api.WRITABLE_KEYS) if f".{name}." in k)
    res = client.post(url, json={"values": {key: "typed-value"}})
    assert res.json()["ok"] is True
    assert seen[0][key] == "typed-value"
    assert runtime_config.get_with_fallback(key) != "typed-value"


def test_igdb_test_mints_with_typed_credentials_and_keeps_nothing(monkeypatch):
    from arcadarr.metadata import igdb

    runtime_config.set_value(igdb.TOKEN_KEY, "saved-token")
    runtime_config.set_value(igdb.TOKEN_EXP_KEY, 9_999_999_999)
    minted = []

    def mint(self):
        minted.append((self.client_id, self.client_secret))
        return "typed-token", 9_999_999_999

    monkeypatch.setattr(igdb.IGDBProvider, "_mint_token", mint)
    with runtime_config.overriding({igdb.CLIENT_ID_KEY: "cid", igdb.CLIENT_SECRET_KEY: "typed-secret"}):
        assert igdb.IGDBProvider.from_config()._token() == "typed-token"
    assert minted == [("cid", "typed-secret")]
    assert runtime_config.get_with_fallback(igdb.TOKEN_KEY) == "saved-token"
