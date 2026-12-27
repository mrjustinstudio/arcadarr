"""Download care: stalled / errored / vanished downloads, blocklist, seeding
rules and removing finished public torrents."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from arcadarr import download, runtime_config
from arcadarr.download.base import DownloadJob
from arcadarr.services import download_care, grab_sweep, indexer_registry, queue_watcher, seeding

T0 = datetime(2026, 12, 10, 12, 0)
HASH = "c" * 40


class FakeClient:
    name = "qbittorrent"

    def __init__(self, jobs=()):
        self.jobs = list(jobs)
        self.removed = []
        self.limits = []

    def list(self):
        return self.jobs

    def remove(self, info_hash, *, delete_files=False):
        self.removed.append((info_hash, delete_files))

    def set_share_limits(self, info_hash, ratio, minutes, inactive):
        self.limits.append((info_hash, ratio, minutes, inactive))


@pytest.fixture(autouse=True)
def _privacy(monkeypatch):
    seeding.clear_cache()
    monkeypatch.setattr(seeding, "privacy_map", lambda force=False: {"pubix": "public", "privix": "private"})
    notes = []
    monkeypatch.setattr(download_care, "_notify", lambda s, grab, reason: notes.append(reason))
    yield notes
    seeding.clear_cache()


def _job(progress=0.3, state="stalleddl", **kw):
    return DownloadJob(info_hash=HASH, name="Mario (USA)", progress=progress, state=state,
                       save_path="/dl", size_bytes=100, **kw)


def _grab(client, indexer="pubix", status="downloading"):
    from arcadarr.db import SessionLocal
    from arcadarr.models import Grab, GrabStatus

    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    with SessionLocal() as s:
        grab = Grab(game_id=g["id"], indexer_name=indexer, release_title="Mario (USA) [b1]",
                    release_url="http://x", info_hash=HASH, size_bytes=100, status=GrabStatus(status))
        s.add(grab)
        s.commit()
        return g["id"], grab.id


def _run(fake, now):
    from arcadarr.db import SessionLocal

    with SessionLocal() as s:
        out = download_care.run(s, fake, {j.info_hash: j for j in fake.jobs}, now)
        s.commit()
    return out


def _load(grab_id):
    from arcadarr.db import SessionLocal
    from arcadarr.models import Grab

    with SessionLocal() as s:
        g = s.get(Grab, grab_id)
        s.expunge(g)
        return g


def _blocklist():
    from arcadarr.db import SessionLocal
    from arcadarr.models import BlocklistEntry

    with SessionLocal() as s:
        return [(e.game_id, e.release_title) for e in s.query(BlocklistEntry).all()]


# ---------- stalled / errored / missing ----------


def test_stalled_public_download_is_failed_blocklisted_removed_and_searched_again(client):
    from arcadarr.db import SessionLocal
    from arcadarr.models import Game

    game_id, grab_id = _grab(client)
    with SessionLocal() as s:
        s.get(Game, game_id).last_searched_at = T0
        s.commit()
    fake = FakeClient([_job()])

    assert _run(fake, T0)["failed"] == 0  # first sight starts the clock
    assert _run(fake, T0 + timedelta(hours=5))["failed"] == 0
    assert _run(fake, T0 + timedelta(hours=6))["failed"] == 1

    grab = _load(grab_id)
    assert grab.status.value == "failed"
    assert "No download progress for 6 hours (stuck at 30%)" in grab.failure_reason
    assert fake.removed == [(HASH, True)]
    assert _blocklist() == [(game_id, "Mario (USA) [b1]")]
    with SessionLocal() as s:
        assert s.get(Game, game_id).last_searched_at is None  # due again right away


def test_progress_restarts_the_clock(client):
    _, grab_id = _grab(client)
    fake = FakeClient([_job(progress=0.3)])
    _run(fake, T0)
    fake.jobs = [_job(progress=0.4)]
    _run(fake, T0 + timedelta(hours=5))
    assert _run(fake, T0 + timedelta(hours=10))["failed"] == 0
    assert _run(fake, T0 + timedelta(hours=11))["failed"] == 1


def test_paused_download_is_not_stalled(client):
    _, grab_id = _grab(client)
    fake = FakeClient([_job(state="stoppeddl")])
    for h in (0, 7, 14):
        assert _run(fake, T0 + timedelta(hours=h))["failed"] == 0
    assert _load(grab_id).status.value == "downloading"


def test_stalled_hours_zero_turns_it_off(client):
    runtime_config.set_value("download_care.stalled_hours", "0")
    _grab(client)
    fake = FakeClient([_job()])
    _run(fake, T0)
    assert _run(fake, T0 + timedelta(days=3))["failed"] == 0


def test_errored_public_download_fails_at_once(client):
    _, grab_id = _grab(client)
    fake = FakeClient([_job(state="missingfiles")])
    assert _run(fake, T0)["failed"] == 1
    assert "missingfiles" in _load(grab_id).failure_reason


def test_private_tracker_download_is_only_flagged_once(client, _privacy):
    _, grab_id = _grab(client, indexer="privix")
    fake = FakeClient([_job(state="error")])
    assert _run(fake, T0)["flagged"] == 1
    assert _run(fake, T0 + timedelta(hours=1))["flagged"] == 0
    grab = _load(grab_id)
    assert grab.status.value == "downloading"
    assert grab.failure_reason.startswith("Flagged: ")
    assert fake.removed == []
    assert _blocklist() == []
    assert len(_privacy) == 1


def test_unknown_site_counts_as_private(client, monkeypatch):
    monkeypatch.setattr(seeding, "privacy_map", lambda force=False: {})
    _grab(client, indexer="mystery")
    fake = FakeClient([_job(state="error")])
    assert _run(fake, T0) == {"failed": 0, "flagged": 1, "limits_set": 0, "removed": 0}
    assert fake.removed == []


def test_download_that_vanished_is_dropped_but_not_blocklisted(client):
    _, grab_id = _grab(client)
    fake = FakeClient([])
    assert _run(fake, T0)["failed"] == 0
    assert _run(fake, T0 + timedelta(minutes=9))["failed"] == 0
    assert _run(fake, T0 + timedelta(minutes=10))["failed"] == 1
    grab = _load(grab_id)
    assert grab.status.value == "failed"
    assert "disappeared" in grab.failure_reason
    assert _blocklist() == []


def test_finished_download_waiting_for_its_copy_is_never_judged(client):
    _, grab_id = _grab(client)
    fake = FakeClient([_job(progress=1.0, state="stoppedup")])
    _run(fake, T0)
    assert _run(fake, T0 + timedelta(days=2))["failed"] == 0
    assert _load(grab_id).status.value == "downloading"


# ---------- seeding rules ----------


def test_seeding_rules_are_off_by_default(client):
    _grab(client)
    fake = FakeClient([_job(progress=0.5, state="downloading", ratio_limit=-2, seeding_time_limit=-2)])
    _run(fake, T0)
    assert fake.limits == []


def test_seeding_rules_public_and_private(client):
    runtime_config.set_value("download_care.seed_rules_enabled", "true")
    _grab(client, indexer="pubix")
    fake = FakeClient([_job(progress=0.5, state="downloading", ratio_limit=-2, seeding_time_limit=-2)])
    assert _run(fake, T0)["limits_set"] == 1
    assert fake.limits == [(HASH, 1.0, 1440, -2)]

    # Already matching: nothing sent again.
    fake.jobs = [_job(progress=0.5, state="downloading", ratio_limit=1.0, seeding_time_limit=1440)]
    assert _run(fake, T0)["limits_set"] == 0


def test_private_tracker_seeds_without_limit(client):
    runtime_config.set_value("download_care.seed_rules_enabled", "true")
    _grab(client, indexer="privix")
    fake = FakeClient([_job(progress=0.5, state="downloading", ratio_limit=-2, seeding_time_limit=-2)])
    _run(fake, T0)
    assert fake.limits == [(HASH, -1.0, -1, -1)]


# ---------- removing finished public torrents ----------


def test_finished_public_torrent_removed_only_when_turned_on(client):
    _, grab_id = _grab(client, status="imported")
    fake = FakeClient([_job(progress=1.0, state="stoppedup")])
    assert _run(fake, T0)["removed"] == 0  # off by default

    runtime_config.set_value("download_care.remove_completed_public", "true")
    fake.jobs = [_job(progress=1.0, state="uploading")]
    assert _run(fake, T0)["removed"] == 0  # still seeding
    fake.jobs = [_job(progress=1.0, state="stoppedup")]
    assert _run(fake, T0)["removed"] == 1
    assert fake.removed == [(HASH, True)]
    assert _load(grab_id).removed_from_client_at == T0
    assert _run(fake, T0)["removed"] == 0  # once


def test_private_torrent_is_never_removed(client):
    runtime_config.set_value("download_care.remove_completed_public", "true")
    _grab(client, indexer="privix", status="imported")
    fake = FakeClient([_job(progress=1.0, state="stoppedup")])
    assert _run(fake, T0)["removed"] == 0
    assert fake.removed == []


# ---------- queue watcher runs it; a failed listing never does ----------


def test_queue_watcher_runs_download_care(client, monkeypatch):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    _, grab_id = _grab(client)
    fake = FakeClient([_job(state="error")])
    monkeypatch.setattr(download, "get_active_client", lambda: fake)
    queue_watcher.run_queue_watcher()
    assert _load(grab_id).status.value == "failed"


def test_unreachable_client_never_drops_downloads(client, monkeypatch):
    _, grab_id = _grab(client)

    class Down(FakeClient):
        def list(self):
            raise ConnectionError("down")

    monkeypatch.setattr(download, "get_active_client", lambda: Down())
    for _ in range(3):
        queue_watcher.run_queue_watcher()
    grab = _load(grab_id)
    assert grab.status.value == "downloading"
    assert grab.progress_seen is None


# ---------- grab sweep + blocklist ----------


def _prowlarr(monkeypatch, titles):
    from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer

    indexer_registry.clear_cache()
    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")
    rows = [{"title": t, "downloadUrl": "magnet:?xt=urn:btih:" + str(i) * 40, "size": 1, "seeders": 50 - i}
            for i, t in enumerate(titles, start=1)]
    monkeypatch.setattr(ProwlarrIndexer, "_get", lambda self, p, params=None: rows if "search" in p else [])


def test_sweep_skips_blocklisted_releases(client, monkeypatch):
    from arcadarr.db import SessionLocal
    from arcadarr.download.qbittorrent import QBittorrentClient
    from arcadarr.services import blocklist

    _prowlarr(monkeypatch, ["Mario (USA)", "Mario (USA) (Rev 1)"])
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    sent = []
    monkeypatch.setattr(QBittorrentClient, "add", lambda self, url, **kw: sent.append(url) or None)
    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    with SessionLocal() as s:
        blocklist.add(s, g["id"], "Mario (USA)", "x", "bad")
        s.commit()
    grab_sweep.run_grab_sweep(pacing_seconds=0)
    detail = client.get(f"/api/games/{g['id']}").json()
    assert [gr["release_title"] for gr in detail["grabs"]] == ["Mario (USA) (Rev 1)"]
    indexer_registry.clear_cache()


def _refusing_qb(monkeypatch, reason):
    from arcadarr.download.qbittorrent import DownloadRefused, QBittorrentClient

    calls = []

    def refuse(self, url, **kw):
        calls.append(url)
        raise DownloadRefused(reason)

    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    monkeypatch.setattr(QBittorrentClient, "add", refuse)
    return calls


def _clear_retry_times():
    from arcadarr.db import SessionLocal
    from arcadarr.models import Grab

    with SessionLocal() as s:
        for gr in s.query(Grab).all():
            gr.retry_after_at = None
        s.commit()


def test_refused_release_is_blocklisted(client, monkeypatch):
    _prowlarr(monkeypatch, ["Mario (USA)"])
    _refusing_qb(monkeypatch, "Download refused (HTTP 406): VIP only")
    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    grab_sweep.run_grab_sweep(pacing_seconds=0)
    assert _blocklist() == [(g["id"], "Mario (USA)")]
    indexer_registry.clear_cache()


def test_grab_limit_sets_the_release_aside_without_blocklisting(client, monkeypatch):
    _prowlarr(monkeypatch, ["Mario (USA)"])
    calls = _refusing_qb(monkeypatch, "Download refused (HTTP 429): grab limit reached")
    client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"})
    grab_sweep.run_grab_sweep(pacing_seconds=0)
    assert _blocklist() == []
    _clear_retry_times()
    second = grab_sweep.run_grab_sweep(pacing_seconds=0)
    assert second["no_release"] == 1  # set aside for LIMIT_HOURS
    assert len(calls) == 1
    indexer_registry.clear_cache()


def test_blocklist_api_lists_and_removes(client):
    from arcadarr.db import SessionLocal
    from arcadarr.services import blocklist

    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    with SessionLocal() as s:
        blocklist.add(s, g["id"], "Mario (USA)", "pubix", "stalled")
        blocklist.add(s, g["id"], "Mario (USA)", "pubix", "again")  # same title: one entry
        s.commit()
    items = client.get("/api/blocklist").json()
    assert len(items) == 1
    assert items[0]["game_title"] == "Mario"
    assert items[0]["reason"] == "stalled"
    assert client.delete(f"/api/blocklist/{items[0]['id']}").status_code == 204
    assert client.get("/api/blocklist").json() == []
    assert client.delete(f"/api/blocklist/{items[0]['id']}").status_code == 404
