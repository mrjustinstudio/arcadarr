"""ARCADARR_LIBRARY_ORGANIZE: the environment decides whether imports are
filed into the library, over Settings > Maintenance (for read-only,
in-place library mounts set up in compose)."""

from __future__ import annotations

import pytest

from arcadarr.config import settings
from arcadarr.services import library_dir


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("false", False), ("0", False), ("off", False), ("TRUE", True), ("yes", True), ("", None), (None, None)],
)
def test_env_values(monkeypatch, raw, expected):
    monkeypatch.setattr(settings, "library_organize", raw)
    assert library_dir.organize_from_env() is expected


def test_nonsense_is_ignored(monkeypatch, caplog):
    monkeypatch.setattr(settings, "library_organize", "maybe")
    assert library_dir.organize_from_env() is None
    assert "ARCADARR_LIBRARY_ORGANIZE" in caplog.text


def test_env_wins_over_the_setting(client, monkeypatch):
    from arcadarr import runtime_config

    runtime_config.set_value(library_dir.ORGANIZE_KEY, "true")
    monkeypatch.setattr(settings, "library_organize", "false")
    assert library_dir.organizes() is False
    monkeypatch.setattr(settings, "library_organize", None)
    assert library_dir.organizes() is True


def test_settings_show_it_and_refuse_changes(client, monkeypatch):
    monkeypatch.setattr(settings, "library_organize", "false")
    body = client.get("/api/settings").json()
    assert body["env_controlled"] == {"library.organize": "ARCADARR_LIBRARY_ORGANIZE"}
    assert body["values"]["library.organize"] == "false"
    res = client.put("/api/settings", json={"values": {"library.organize": "true"}})
    assert res.status_code == 400 and "ARCADARR_LIBRARY_ORGANIZE" in res.json()["detail"]
    # Other keys still save.
    assert client.put("/api/settings", json={"values": {"updates.check_enabled": "false"}}).status_code == 200


def test_unset_means_the_setting_decides(client, monkeypatch):
    monkeypatch.setattr(settings, "library_organize", None)
    body = client.get("/api/settings").json()
    assert body["env_controlled"] == {}
    assert client.put("/api/settings", json={"values": {"library.organize": "false"}}).status_code == 200
    assert library_dir.organizes() is False


def test_read_only_library_is_healthy_with_env_false(client, isolated_data_dir, monkeypatch):
    monkeypatch.setattr(settings, "library_organize", "false")
    monkeypatch.setattr(library_dir.os, "access", lambda *a, **k: False)
    h = library_dir.health()
    assert h["ok"] is True and h.get("read_only") is True


def test_read_from_the_environment(monkeypatch):
    from arcadarr.config import Settings

    monkeypatch.setenv("ARCADARR_LIBRARY_ORGANIZE", "false")
    assert Settings().library_organize == "false"
