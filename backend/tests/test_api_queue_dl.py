"""/api/queue and /api/download-clients endpoint behavior."""

from __future__ import annotations

import pytest

from arcadarr import download, runtime_config
from arcadarr.download.base import DownloadJob


# ---------- /api/download-clients ----------


def test_list_clients(client):
    rows = client.get("/api/download-clients").json()
    names = {r["name"] for r in rows}
    assert {"qbittorrent", "deluge", "transmission", "sabnzbd"} <= names
    assert all(r["configured"] is False for r in rows)


def test_list_clients_marks_configured_active(client):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    rows = client.get("/api/download-clients").json()
    qb = next(r for r in rows if r["name"] == "qbittorrent")
    assert qb["configured"] is True
    assert qb["active"] is True


def test_test_unknown_client_404(client):
    assert client.post("/api/download-clients/test/zzz").status_code == 404


def test_test_unconfigured_client(client):
    res = client.post("/api/download-clients/test/qbittorrent").json()
    assert res["ok"] is False
    assert "not configured" in res["message"]


# ---------- /api/queue ----------


def test_queue_empty_when_no_client(client):
    body = client.get("/api/queue").json()
    assert body == {"client": None, "items": []}


def test_queue_lists_jobs(client, monkeypatch):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")

    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    from arcadarr.models import Grab, GrabStatus
    from arcadarr.db import SessionLocal

    with SessionLocal() as s:
        s.add(Grab(
            game_id=g["id"], indexer_name="test", release_title="Mario (USA)",
            release_url="m", info_hash="abc", size_bytes=1, status=GrabStatus.DOWNLOADING,
        ))
        s.commit()

    class FakeClient:
        name = "qbittorrent"
        def list(self):
            return [DownloadJob(
                info_hash="abc", name="Mario (USA).z64", progress=0.5,
                state="downloading", save_path="/dl", size_bytes=1024,
                eta_seconds=120, seeders=5,
            )]
        def remove(self, *a, **kw): pass

    monkeypatch.setattr(download, "get_active_client", lambda: FakeClient())

    body = client.get("/api/queue").json()
    assert body["client"] == "qbittorrent"
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["info_hash"] == "abc"
    assert item["progress"] == 0.5
    assert item["game_title"] == "Mario"


def test_queue_502_when_client_errors(client, monkeypatch):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")

    class BoomClient:
        name = "qbittorrent"
        def list(self):
            raise RuntimeError("connection refused")
        def remove(self, *a, **kw): pass

    monkeypatch.setattr(download, "get_active_client", lambda: BoomClient())
    res = client.get("/api/queue")
    assert res.status_code == 502


def test_queue_delete_marks_grab_failed(client, monkeypatch):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")

    g = client.post("/api/games", json={"title": "X", "platform_slug": "n64"}).json()
    from arcadarr.models import Grab, GrabStatus
    from arcadarr.db import SessionLocal

    with SessionLocal() as s:
        s.add(Grab(
            game_id=g["id"], indexer_name="t", release_title="X",
            release_url="m", info_hash="cancel-me", size_bytes=1, status=GrabStatus.DOWNLOADING,
        ))
        s.commit()

    removed = []

    class FakeClient:
        name = "qbittorrent"
        def list(self): return []
        def remove(self, info_hash, *, delete_files=False):
            removed.append((info_hash, delete_files))

    monkeypatch.setattr(download, "get_active_client", lambda: FakeClient())

    res = client.delete("/api/queue/cancel-me")
    assert res.status_code == 204
    assert removed == [("cancel-me", False)]

    detail = client.get(f"/api/games/{g['id']}").json()
    assert detail["grabs"][0]["status"] == "failed"


# ---------- /api/system/loops ----------


def test_loops_endpoint_lists_known_loops(client):
    rows = client.get("/api/system/loops").json()
    names = {r["name"] for r in rows}
    assert names == {
        "queue_watcher", "grab_sweep", "discovery", "rescan",
        "backup", "library_audit", "digest", "dat_fetcher", "import_lists",
    }


def test_loops_disabled_by_default(client):
    rows = client.get("/api/system/loops").json()
    for r in rows:
        assert r["enabled"] is False


def test_loops_enable_via_settings(client):
    client.put(
        "/api/settings",
        json={"values": {"loops.queue_watcher.enabled": "true"}},
    )
    rows = client.get("/api/system/loops").json()
    queue = next(r for r in rows if r["name"] == "queue_watcher")
    assert queue["enabled"] is True


def test_manual_trigger_records_run(client):
    res = client.post("/api/system/loops/queue_watcher/run").json()
    assert res["ok"] is True
    assert res["finished_at"] >= res["started_at"]


def test_manual_trigger_unknown_loop(client):
    assert client.post("/api/system/loops/no-such-loop/run").status_code == 404
