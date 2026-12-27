"""Runtime config — Setting-table-first, env-fallback resolution."""

from __future__ import annotations

from arcadarr import runtime_config
from arcadarr.config import settings


def test_falls_back_to_env_default():
    assert runtime_config.get_with_fallback("port") == settings.port


def test_setting_row_overrides_env(session):
    from arcadarr.models import Setting

    session.add(Setting(key="port", value="9999"))
    session.commit()
    assert runtime_config.get_with_fallback("port") == 9999


def test_string_keys_round_trip():
    runtime_config.set_value("metadata.igdb_client_id", "my-client")
    assert runtime_config.get_with_fallback("metadata.igdb_client_id") == "my-client"


def test_bool_coercion(session, monkeypatch):
    monkeypatch.setattr(settings, "library_dir", None)
    runtime_config.set_value("port", "true")
    # ``port`` is int, "true" can't coerce to int — falls back to raw string.
    assert runtime_config.get_with_fallback("port") == "true"


def test_explicit_default_used_when_no_env_no_row():
    out = runtime_config.get_with_fallback("does.not.exist", default="fallback")
    assert out == "fallback"


def test_returns_none_when_no_default_no_env():
    assert runtime_config.get_with_fallback("does.not.exist") is None


def test_set_value_updates_existing(session):
    runtime_config.set_value("download.client", "qbittorrent")
    runtime_config.set_value("download.client", "deluge")
    assert runtime_config.get_with_fallback("download.client") == "deluge"


def test_delete_reverts_to_env():
    runtime_config.set_value("port", "9999")
    assert runtime_config.get_with_fallback("port") == 9999
    runtime_config.delete("port")
    assert runtime_config.get_with_fallback("port") == settings.port


def test_set_none_clears_value():
    runtime_config.set_value("metadata.igdb_client_id", "abc")
    runtime_config.set_value("metadata.igdb_client_id", None)
    # Row exists with NULL value, so env fallback kicks in (and there's no
    # env attribute for this key, so we get None).
    assert runtime_config.get_with_fallback("metadata.igdb_client_id") is None
