"""System > Status: version, database, last backup, next jobs and the
health checks (indexers, download clients, import lists, folders)."""

from __future__ import annotations

import pytest

from arcadarr import migrations
from arcadarr.services import health_checks, loop_status


@pytest.fixture(autouse=True)
def _fresh():
    health_checks.clear_cache()
    loop_status.clear()
    yield
    health_checks.clear_cache()
    loop_status.clear()


def _by_id(checks):
    return {c["id"]: c for c in checks}


def test_status_shows_version_database_backup_and_jobs(client, isolated_data_dir):
    client.post("/api/system/backups")
    body = client.get("/api/system/status").json()
    assert body["version"]
    assert body["schema_version"] == migrations.latest_version() == body["latest_schema_version"]
    assert body["database"]["kind"] in ("sqlite", "postgresql")
    if body["database"]["kind"] == "sqlite":
        assert body["database"]["size_bytes"] > 0
        assert body["last_backup"]["name"].startswith("arcadarr-")
    names = {j["name"] for j in body["jobs"]}
    assert {"backup", "grab_sweep", "update_check", "health"} <= names
    assert body["health"] in ("ok", "warn", "fail")


def test_nothing_set_up_warns_about_indexers_and_clients(client):
    checks = _by_id(client.get("/api/system/status").json()["checks"])
    assert checks["indexers"]["status"] == "warn"
    assert checks["download_clients"]["status"] == "warn"
    assert checks["database"]["status"] == "ok"
    assert checks["data_folder"]["status"] == "ok"


class _Fake:
    def __init__(self, ok, msg):
        self.ok, self.msg, self.calls = ok, msg, 0

    def test_connection(self):
        self.calls += 1
        return self.ok, self.msg


def test_prowlarr_check_is_cached_until_refresh(client, monkeypatch):
    from arcadarr.indexers import prowlarr

    fake = _Fake(False, "connection refused")
    monkeypatch.setattr(prowlarr.ProwlarrIndexer, "from_config", classmethod(lambda cls: fake))
    checks = _by_id(client.get("/api/system/status").json()["checks"])
    assert checks["prowlarr"]["status"] == "fail"
    assert "connection refused" in checks["prowlarr"]["message"]
    assert "indexers" not in checks  # one is set up
    client.get("/api/system/status")
    assert fake.calls == 1
    client.get("/api/system/status?refresh=true")
    assert fake.calls == 2


def test_download_client_check(client, monkeypatch):
    from arcadarr import download

    fake = _Fake(True, "qBittorrent 5.1")
    monkeypatch.setattr(download, "configured_clients", lambda: {"qbittorrent": fake})
    checks = _by_id(client.get("/api/system/status").json()["checks"])
    assert checks["download_client.qbittorrent"]["status"] == "ok"
    assert "download_clients" not in checks


def test_import_list_errors_show(client):
    loop_status.record_run(
        "import_lists",
        ok=False,
        message="added 0 from 1 lists",
        detail={"results": [{"list": "custom", "label": "Custom list", "ok": False, "error": "HTTP 404"}]},
    )
    checks = _by_id(client.get("/api/system/status").json()["checks"])
    assert checks["import_lists"]["status"] == "warn"
    assert "Custom list: HTTP 404" in checks["import_lists"]["message"]


def test_data_folder_permissions(client, monkeypatch):
    monkeypatch.setattr(health_checks.os, "access", lambda *a, **k: False)
    checks = _by_id(client.get("/api/system/status").json()["checks"])
    assert checks["data_folder"]["status"] == "fail"
    assert "PUID/PGID" in checks["data_folder"]["message"]


def test_recycle_bin_missing(client, isolated_data_dir):
    from arcadarr import runtime_config

    runtime_config.set_value("library.recycle_bin", str(isolated_data_dir / "nope"))
    checks = _by_id(client.get("/api/system/status").json()["checks"])
    assert checks["recycle_bin"]["status"] == "fail"


def test_status_needs_sign_in(isolated_data_dir):
    from fastapi.testclient import TestClient

    from arcadarr import runtime_config, security
    from arcadarr.main import create_app

    runtime_config.delete(security.AUTH_REQUIRED_KEY)
    with TestClient(create_app()) as c:
        assert c.get("/api/system/status").status_code == 401


def test_health_issue_is_notified_once_until_it_recovers(client, monkeypatch):
    from arcadarr.services import notifications

    sent = []
    monkeypatch.setattr(notifications, "emit", lambda event, **ctx: sent.append((event, ctx)))
    failing = [{"id": "prowlarr", "name": "Prowlarr", "status": "fail", "message": "down"}]
    assert health_checks.notify_new_failures(failing) == ["prowlarr"]
    assert health_checks.notify_new_failures(failing) == []
    assert sent == [("health_issue", {"title": "Prowlarr", "check": "prowlarr", "reason": "down"})]
    health_checks.notify_new_failures([])  # recovered
    assert health_checks.notify_new_failures(failing) == ["prowlarr"]
    assert len(sent) == 2
