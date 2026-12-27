"""grab_sweep + queue_watcher one-shot runs (loop runner not exercised)."""

from __future__ import annotations

import hashlib

import pytest

from arcadarr import download, runtime_config
from arcadarr.download.base import DownloadJob
from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer, Release
from arcadarr.services import grab_sweep, queue_watcher, indexer_registry


@pytest.fixture(autouse=True)
def reset_registry():
    indexer_registry.clear_cache()
    yield
    indexer_registry.clear_cache()


# ---------- grab_sweep ----------


def test_run_grab_sweep_no_eligible_games(client):
    summary = grab_sweep.run_grab_sweep()
    assert summary["considered"] == 0


def test_run_grab_sweep_no_indexer(client):
    client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"})
    summary = grab_sweep.run_grab_sweep()
    assert summary["considered"] == 1
    # No release found because no indexer is configured.
    assert summary["no_release"] == 1


def test_run_grab_sweep_picks_release_no_client(client, monkeypatch):
    """When indexers find a match but no download client is configured,
    we record skipped_no_client without writing a Grab."""
    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")

    monkeypatch.setattr(
        ProwlarrIndexer,
        "_get",
        lambda self, path, params=None: [
            {
                "title": "Mario (USA)",
                "downloadUrl": "magnet:?xt=urn:btih:" + "a" * 40,
                "size": 1_000_000,
                "seeders": 10,
                "indexer": "test",
            }
        ],
    )

    client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"})
    summary = grab_sweep.run_grab_sweep(pacing_seconds=0)
    assert summary["considered"] == 1
    assert summary["skipped_no_client"] == 1
    assert summary["grabbed"] == 0


def test_run_grab_sweep_creates_grab_when_client_configured(client, monkeypatch):
    """End-to-end happy path: indexer finds release → pick_release picks
    it → client.add succeeds → Grab written → game flips to GRABBING."""
    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")

    monkeypatch.setattr(
        ProwlarrIndexer,
        "_get",
        lambda self, path, params=None: [
            {
                "title": "Mario (USA) (No-Intro)",
                "downloadUrl": "magnet:?xt=urn:btih:" + "b" * 40,
                "size": 1_000_000,
                "seeders": 25,
                "indexer": "test",
            }
        ],
    )

    captured = {}

    def fake_add(self, url, *, category="arcadarr"):
        captured["url"] = url
        return "b" * 40

    from arcadarr.download.qbittorrent import QBittorrentClient

    monkeypatch.setattr(QBittorrentClient, "add", fake_add)

    g = client.post(
        "/api/games", json={"title": "Mario", "platform_slug": "n64"}
    ).json()
    summary = grab_sweep.run_grab_sweep(pacing_seconds=0)
    assert summary["grabbed"] == 1
    assert "magnet:?xt=urn:btih" in captured["url"]

    detail = client.get(f"/api/games/{g['id']}").json()
    assert detail["status"] == "grabbing"
    assert len(detail["grabs"]) == 1
    assert detail["grabs"][0]["info_hash"] == "b" * 40


def test_run_grab_sweep_skips_already_grabbed(client, monkeypatch):
    """Once a game has an active Grab, the sweep skips it."""
    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")

    monkeypatch.setattr(
        ProwlarrIndexer, "_get",
        lambda self, p, params=None: [{"title": "X (USA)", "downloadUrl": "magnet:?xt=urn:btih:" + "c" * 40, "size": 1, "seeders": 5}],
    )
    from arcadarr.download.qbittorrent import QBittorrentClient
    monkeypatch.setattr(QBittorrentClient, "add", lambda self, url, **kw: "c" * 40)

    client.post("/api/games", json={"title": "X", "platform_slug": "n64"})
    grab_sweep.run_grab_sweep(pacing_seconds=0)
    second = grab_sweep.run_grab_sweep(pacing_seconds=0)
    # Already has an active grab → not eligible the second time.
    assert second["considered"] == 0


# ---------- queue_watcher ----------


def test_run_queue_watcher_no_client_returns_zero(client):
    summary = queue_watcher.run_queue_watcher()
    assert summary == {"matched": 0, "imported": 0, "failed": 0}


def test_queue_watcher_promotes_finished_to_imported(client, isolated_data_dir, monkeypatch):
    """A Grab whose info_hash matches a completed job in the client
    list should be imported and marked IMPORTED."""
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")

    library = isolated_data_dir / "library"
    rom = library / "Mario (USA).z64"
    rom.write_bytes(b"\xab" * 4096)

    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()

    info_hash = "d" * 40
    from arcadarr.models import Grab, GrabStatus
    from arcadarr.db import SessionLocal

    with SessionLocal() as s:
        s.add(Grab(
            game_id=g["id"],
            indexer_name="test",
            release_title="Mario (USA)",
            release_url="magnet:test",
            info_hash=info_hash,
            size_bytes=4096,
            status=GrabStatus.GRABBED,
        ))
        s.commit()

    # Mock the active client.list() to report the job as completed.
    monkeypatch.setattr(
        download, "get_active_client",
        lambda: _FakeClient([
            DownloadJob(
                info_hash=info_hash,
                name="Mario (USA).z64",
                progress=1.0,
                state="seeding",
                save_path=str(library),
                size_bytes=4096,
            )
        ]),
    )

    summary = queue_watcher.run_queue_watcher()
    assert summary["matched"] == 1
    assert summary["imported"] == 1

    detail = client.get(f"/api/games/{g['id']}").json()
    assert len(detail["editions"]) == 1
    assert detail["grabs"][0]["status"] == "imported"


def test_queue_watcher_marks_in_progress_jobs_downloading(client, monkeypatch):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    g = client.post("/api/games", json={"title": "X", "platform_slug": "n64"}).json()

    info_hash = "e" * 40
    from arcadarr.models import Grab, GrabStatus
    from arcadarr.db import SessionLocal
    with SessionLocal() as s:
        s.add(Grab(
            game_id=g["id"],
            indexer_name="test", release_title="X (USA)",
            release_url="m", info_hash=info_hash, size_bytes=100,
            status=GrabStatus.GRABBED,
        ))
        s.commit()

    monkeypatch.setattr(
        download, "get_active_client",
        lambda: _FakeClient([
            DownloadJob(
                info_hash=info_hash, name="X", progress=0.4,
                state="downloading", save_path="/x", size_bytes=100,
            )
        ]),
    )

    summary = queue_watcher.run_queue_watcher()
    assert summary["matched"] == 1
    assert summary["imported"] == 0

    detail = client.get(f"/api/games/{g['id']}").json()
    assert detail["grabs"][0]["status"] == "downloading"


# ---------- helpers ----------


class _FakeClient:
    name = "qbittorrent"

    def __init__(self, jobs):
        self._jobs = jobs

    def list(self):
        return self._jobs

    def add(self, url, **kw):
        return None

    def remove(self, info_hash, **kw):
        pass

    def test_connection(self):
        return True, "fake"
