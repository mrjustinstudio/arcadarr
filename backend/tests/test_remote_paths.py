"""Remote path mappings + waiting for a finished download's files to land."""

from __future__ import annotations

from pathlib import Path

import pytest

from arcadarr import download, runtime_config
from arcadarr.download.base import DownloadJob
from arcadarr.download.qbittorrent import _to_job
from arcadarr.services import queue_watcher, remote_paths

# ---------- parsing + translation ----------


def test_parse_splits_lines_and_semicolons_longest_first():
    pairs = remote_paths.parse("/seed=/a\n/seed/games=/b ; junk ;  =x; /c=  ")
    assert pairs == [("/seed/games", "/b"), ("/seed", "/a")]


def test_to_local_uses_most_specific_mapping():
    pairs = remote_paths.parse("/home/me/dl=/downloads;/home/me/dl/arcadarr=/roms-in")
    assert remote_paths.to_local("/home/me/dl/arcadarr/Mario (USA).zip", pairs) == str(
        Path("/roms-in") / "Mario (USA).zip"
    )
    assert remote_paths.to_local("/home/me/dl/other/x.iso", pairs) == str(Path("/downloads") / "other/x.iso")


def test_to_local_exact_prefix_and_no_partial_word_match():
    pairs = remote_paths.parse("/data/torrents=/t")
    assert remote_paths.to_local("/data/torrents", pairs) == "/t"
    # "/data/torrents2" is a different folder, not inside "/data/torrents".
    assert remote_paths.to_local("/data/torrents2/x", pairs) == "/data/torrents2/x"


def test_to_local_accepts_windows_style_client_paths():
    pairs = remote_paths.parse(r"D:\Downloads=/mnt/d")
    local = remote_paths.to_local(r"D:\Downloads\Game\disc.iso", pairs)
    assert local == str(Path("/mnt/d") / "Game/disc.iso")


def test_to_local_without_mappings_returns_path_unchanged(client):
    assert remote_paths.to_local("/anything/here") == "/anything/here"


def test_setting_is_writable_and_read_back(client):
    r = client.put("/api/settings", json={"values": {remote_paths.SETTING_KEY: "/seed=/local"}})
    assert r.status_code == 200
    assert remote_paths.configured() == [("/seed", "/local")]


def test_qbittorrent_job_carries_content_path():
    job = _to_job({"hash": "a" * 40, "name": "G", "state": "stoppedUP", "progress": 1,
                   "save_path": "/seed", "content_path": "/seed/G", "size": 10})
    assert job.content_path == "/seed/G"


# ---------- waiting for files to land ----------


class _FakeClient:
    name = "qbittorrent"

    def __init__(self, jobs):
        self._jobs = jobs

    def list(self):
        return self._jobs


def _grab(game_id: int, info_hash: str, size: int):
    from arcadarr.db import SessionLocal
    from arcadarr.models import Grab, GrabStatus

    with SessionLocal() as s:
        s.add(Grab(game_id=game_id, indexer_name="t", release_title="Mario (USA)",
                   release_url="magnet:t", info_hash=info_hash, size_bytes=size,
                   status=GrabStatus.GRABBED))
        s.commit()


def test_finished_download_waits_until_files_arrive(client, isolated_data_dir, monkeypatch):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    landing = isolated_data_dir / "landing"
    landing.mkdir()
    runtime_config.set_value(remote_paths.SETTING_KEY, f"/seedbox/downloads={landing}")

    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    info_hash = "f" * 40
    _grab(g["id"], info_hash, 4096)
    job = DownloadJob(info_hash=info_hash, name="Mario (USA).z64", progress=1.0, state="stoppedup",
                      save_path="/seedbox/downloads", size_bytes=4096,
                      content_path="/seedbox/downloads/Mario (USA).z64")
    monkeypatch.setattr(download, "get_active_client", lambda: _FakeClient([job]))

    # Finished on the seedbox, nothing copied home yet: keep waiting.
    summary = queue_watcher.run_queue_watcher()
    assert summary == {"matched": 1, "imported": 0, "failed": 0}
    assert client.get(f"/api/games/{g['id']}").json()["grabs"][0]["status"] == "downloading"

    # Half copied: still waiting.
    rom = landing / "Mario (USA).z64"
    rom.write_bytes(b"\xab" * 2048)
    assert queue_watcher.run_queue_watcher()["imported"] == 0

    # Fully landed: imported from the mapped local path.
    rom.write_bytes(b"\xab" * 4096)
    summary = queue_watcher.run_queue_watcher()
    assert summary["imported"] == 1
    detail = client.get(f"/api/games/{g['id']}").json()
    assert detail["grabs"][0]["status"] == "imported"
    assert len(detail["editions"]) == 1


def test_files_in_a_copy_jobs_partial_folder_do_not_count(tmp_path):
    folder = tmp_path / "Game (USA)"
    (folder / ".~tmp~").mkdir(parents=True)
    (folder / ".~tmp~" / "disc.bin").write_bytes(b"x" * 100)
    assert not queue_watcher._landed(folder, 100)
    (folder / "disc.bin").write_bytes(b"x" * 100)
    assert queue_watcher._landed(folder, 100)


def test_landed_needs_some_bytes_when_size_unknown(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert not queue_watcher._landed(empty, None)
    assert not queue_watcher._landed(tmp_path / "missing", None)
    (empty / "a.bin").write_bytes(b"1")
    assert queue_watcher._landed(empty, None)


# ---------- which client states count as finished ----------


@pytest.mark.parametrize(
    ("state", "progress", "finished"),
    [
        # qBittorrent 5 renamed pausedUP to stoppedUP; a stopped finished
        # torrent (normal once a ratio goal is met) must still import.
        ("stoppedup", 0.9985, True),
        ("pausedup", 0.9985, True),
        ("stalledup", 0.9985, True),
        ("queuedup", 0.9985, True),
        # Half-done downloads someone paused or stopped are not finished.
        ("stoppeddl", 0.5, False),
        ("pauseddl", 0.5, False),
        ("stopped", 0.4, False),  # Transmission
        ("paused", 0.4, False),  # Deluge
        # 100% always counts, whatever the state is called.
        ("stopped", 1.0, True),
    ],
)
def test_finished_states(state, progress, finished):
    job = DownloadJob(info_hash="a" * 40, name="G", progress=progress, state=state,
                      save_path="/x", size_bytes=1)
    assert queue_watcher._is_finished(job) is finished
