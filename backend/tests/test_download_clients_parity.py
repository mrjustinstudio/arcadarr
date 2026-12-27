"""NZBGet, rTorrent, Download Station, Flood, aria2 and the blackhole folders.

Every HTTP call is mocked: each client's single transport method
(``_call`` / ``_api`` / ``_request``) or the .torrent / .nzb fetch.
"""

from __future__ import annotations

import base64
import hashlib
import os
import time
import xmlrpc.client

import httpx
import pytest

from arcadarr import download, runtime_config
from arcadarr.download import aria2, blackhole, download_station, flood, nzbget, rtorrent
from arcadarr.download.torrentfile import torrent_info_hash, torrent_name

INFO = b"d6:lengthi10e4:name8:Game.nes12:piece lengthi16384e6:pieces20:" + b"a" * 20 + b"e"
TORRENT = b"d8:announce14:http://tracker4:info" + INFO + b"e"
HASH = hashlib.sha1(INFO).hexdigest()
MAGNET = "magnet:?xt=urn:btih:" + "ab" * 20 + "&dn=Some+Game"


def _fetch_torrent(url):
    return "torrent", TORRENT


# ---------- shared ----------


def test_torrent_name_and_hash():
    assert torrent_name(TORRENT) == "Game.nes"
    assert torrent_info_hash(TORRENT) == HASH
    assert torrent_name(b"not a torrent") is None


def test_registry_and_settings_keys():
    for name in (
        "nzbget",
        "rtorrent",
        "download_station",
        "flood",
        "aria2",
        "torrent_blackhole",
        "usenet_blackhole",
    ):
        assert name in download.CLIENTS
    from arcadarr.api.settings import SECRET_KEYS, WRITABLE_KEYS

    assert "download_clients.nzbget.url" in WRITABLE_KEYS
    assert "download_clients.aria2.secret" in SECRET_KEYS
    assert "download_clients.flood.password" in SECRET_KEYS
    assert "download_clients.torrent_blackhole.watch_folder" in WRITABLE_KEYS


def test_settings_api_masks_new_secrets(client):
    r = client.put(
        "/api/settings",
        json={
            "values": {
                "download_clients.nzbget.url": "http://nzb.test",
                "download_clients.nzbget.password": "pw",
            }
        },
    )
    assert r.status_code == 200, r.text
    vals = client.get("/api/settings").json()["values"]
    assert vals["download_clients.nzbget.url"] == "http://nzb.test"
    assert vals["download_clients.nzbget.password"] == "***"


def test_active_client_picks_a_new_one():
    runtime_config.set_value("download_clients.aria2.url", "http://aria.test:6800")
    assert download.get_active_client().name == "aria2"
    runtime_config.set_value("download_clients.nzbget.url", "http://nzb.test")
    runtime_config.set_value("download_clients.primary", "nzbget")
    assert download.get_active_client().name == "nzbget"


def test_test_endpoint_for_unconfigured_client(client):
    r = client.post("/api/download-clients/test/flood")
    assert r.status_code == 200
    assert r.json()["ok"] is False


def test_test_endpoint_uses_client(client, monkeypatch):
    runtime_config.set_value("download_clients.nzbget.url", "http://nzb.test")
    monkeypatch.setattr(nzbget.NZBGetClient, "_call", lambda self, m, *p: "24.1")
    r = client.post("/api/download-clients/test/nzbget")
    assert r.json() == {"ok": True, "message": "Connected to NZBGet 24.1."}


# ---------- NZBGet ----------


def test_nzbget_add_list_remove(monkeypatch):
    calls = []

    def fake(self, method, *params):
        calls.append((method, params))
        if method == "append":
            return 42
        if method == "listgroups":
            return [
                {
                    "NZBID": 42,
                    "NZBName": "Game (USA)",
                    "FileSizeMB": 100,
                    "RemainingSizeMB": 25,
                    "Status": "DOWNLOADING",
                    "DestDir": "/dl/inter",
                }
            ]
        if method == "history":
            return [
                {
                    "NZBID": 7,
                    "Name": "Other (USA)",
                    "Status": "SUCCESS/ALL",
                    "FinalDir": "/dl/done/Other (USA)",
                    "FileSizeMB": 2,
                    "Kind": "NZB",
                },
                {"NZBID": 8, "Name": "Bad", "Status": "FAILURE/PAR", "DestDir": "/dl/x", "Kind": "NZB"},
                {"NZBID": 9, "Name": "url", "Status": "SUCCESS", "Kind": "URL"},
            ]
        return True

    monkeypatch.setattr(nzbget.NZBGetClient, "_call", fake)
    c = nzbget.NZBGetClient("http://nzb.test", "u", "p")
    assert c.add("http://indexer/get?id=1") == "42"
    assert calls[0][1][1] == "http://indexer/get?id=1"
    assert calls[0][1][2] == "arcadarr"
    jobs = {j.info_hash: j for j in c.list()}
    assert jobs["42"].progress == pytest.approx(0.75)
    assert jobs["7"].state == "completed" and jobs["7"].content_path == "/dl/done/Other (USA)"
    assert jobs["8"].state == "error"
    assert "9" not in jobs
    c.remove("42", delete_files=True)
    assert calls[-1] == ("editqueue", ("GroupFinalDelete", "", [42]))
    c.remove("7")
    assert calls[-1] == ("editqueue", ("HistoryDelete", "", [7]))


def test_nzbget_add_refused(monkeypatch):
    monkeypatch.setattr(nzbget.NZBGetClient, "_call", lambda self, m, *p: 0)
    with pytest.raises(httpx.HTTPError):
        nzbget.NZBGetClient("http://nzb.test").add("http://x/y.nzb")


def test_nzbget_jsonrpc_wire(monkeypatch):
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"result": "21.1"})

    real = httpx.Client
    monkeypatch.setattr(
        nzbget.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    ok, msg = nzbget.NZBGetClient("http://nzb.test:6789/", "nzbget", "tegbzn").test_connection()
    assert ok and "21.1" in msg
    assert seen["url"] == "http://nzb.test:6789/jsonrpc"
    assert seen["auth"].startswith("Basic ")


# ---------- rTorrent ----------


def test_rtorrent_add_torrent_and_magnet(monkeypatch):
    calls = []
    monkeypatch.setattr(rtorrent, "fetch_torrent", _fetch_torrent)
    monkeypatch.setattr(rtorrent.RTorrentClient, "_call", lambda self, m, *p: calls.append((m, p)) or 0)
    c = rtorrent.RTorrentClient("http://rt.test", directory="/downloads/arcadarr")
    assert c.url == "http://rt.test/RPC2"
    assert c.add("http://prowlarr/dl/1") == HASH
    method, params = calls[0]
    assert method == "load.raw_start"
    assert isinstance(params[1], xmlrpc.client.Binary)
    assert "d.custom1.set=arcadarr" in params and "d.directory.set=/downloads/arcadarr" in params
    assert c.add(MAGNET) == "ab" * 20
    assert calls[1][0] == "load.start"


def test_rtorrent_list_only_ours(monkeypatch):
    rows = [
        [HASH.upper(), "Game.nes", 10, 10, 1, 1, 1, "/dl", "/dl/Game.nes", "arcadarr", "", 0],
        ["CD" * 20, "Half", 100, 50, 0, 1, 1, "/dl", "/dl/Half", "arcadarr", "Tracker: timed out", 0],
        ["EF" * 20, "Other", 10, 10, 1, 1, 1, "/dl", "/dl/Other", "movies", "", 0],
    ]
    monkeypatch.setattr(rtorrent.RTorrentClient, "_call", lambda self, m, *p: rows)
    jobs = {j.info_hash: j for j in rtorrent.RTorrentClient("http://rt.test/RPC2").list()}
    assert set(jobs) == {HASH, "cd" * 20}
    assert jobs[HASH].state == "seeding" and jobs[HASH].progress == 1.0
    assert jobs[HASH].content_path == "/dl/Game.nes"
    assert jobs["cd" * 20].state == "downloading" and jobs["cd" * 20].progress == 0.5


def test_rtorrent_xmlrpc_wire(monkeypatch):
    def handler(request: httpx.Request):
        method = xmlrpc.client.loads(request.content)[1]
        assert method == "system.client_version"
        return httpx.Response(200, content=xmlrpc.client.dumps(("0.9.8",), methodresponse=True).encode())

    real = httpx.Client
    monkeypatch.setattr(
        rtorrent.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    ok, msg = rtorrent.RTorrentClient("http://rt.test/rutorrent/plugins/httprpc/action.php").test_connection()
    assert ok and "0.9.8" in msg


def test_rtorrent_remove_uppercases(monkeypatch):
    calls = []
    monkeypatch.setattr(rtorrent.RTorrentClient, "_call", lambda self, m, *p: calls.append((m, p)))
    rtorrent.RTorrentClient("http://rt.test").remove(HASH, delete_files=True)
    assert calls == [("d.erase", (HASH.upper(),))]


# ---------- Download Station ----------


def test_download_station_add_finds_new_task(monkeypatch):
    state = {"tasks": [{"id": "dbid_1"}]}
    calls = []

    def fake(self, method, files=None, **params):
        calls.append((method, params))
        if method == "create":
            state["tasks"].append({"id": "dbid_2"})
            return {}
        return {"tasks": list(state["tasks"]), "total": len(state["tasks"])}

    monkeypatch.setattr(download_station.DownloadStationClient, "_api", fake)
    c = download_station.DownloadStationClient(
        "http://nas:5000", "me", "pw", destination="/downloads/arcadarr"
    )
    assert c.add(MAGNET) == "dbid_2"
    assert ("create", {"uri": MAGNET, "destination": "downloads/arcadarr"}) in calls


def test_download_station_list_maps_states(monkeypatch):
    tasks = [
        {
            "id": "dbid_2",
            "title": "Game.nes",
            "size": 100,
            "status": "finished",
            "additional": {
                "detail": {"destination": "downloads/arcadarr"},
                "transfer": {"size_downloaded": 100},
            },
        },
        {
            "id": "dbid_3",
            "title": "Slow",
            "size": 100,
            "status": "waiting",
            "additional": {
                "detail": {"destination": "downloads/arcadarr"},
                "transfer": {"size_downloaded": 0},
            },
        },
        {
            "id": "dbid_4",
            "title": "Not ours",
            "size": 1,
            "status": "downloading",
            "additional": {"detail": {"destination": "video"}},
        },
    ]
    monkeypatch.setattr(
        download_station.DownloadStationClient, "_api", lambda self, m, files=None, **p: {"tasks": tasks}
    )
    c = download_station.DownloadStationClient(
        "http://nas:5000", "me", "pw", destination="downloads/arcadarr"
    )
    jobs = {j.info_hash: j for j in c.list()}
    assert set(jobs) == {"dbid_2", "dbid_3"}
    assert jobs["dbid_2"].state == "completed" and jobs["dbid_2"].save_path == "/downloads/arcadarr"
    assert jobs["dbid_3"].state == "queued"


def test_download_station_login_error_message(monkeypatch):
    monkeypatch.setattr(
        download_station.DownloadStationClient,
        "_http",
        lambda self, path, params, files=None, post=False: {"success": False, "error": {"code": 400}},
    )
    ok, msg = download_station.DownloadStationClient("http://nas:5000", "me", "bad").test_connection()
    assert not ok and "wrong password" in msg


def test_download_station_relogs_in_after_expiry(monkeypatch):
    answers = [
        {"success": True, "data": {"sid": "s1"}},
        {"success": False, "error": {"code": 106}},
        {"success": True, "data": {"sid": "s2"}},
        {"success": True, "data": {"tasks": [], "total": 0}},
    ]
    monkeypatch.setattr(
        download_station.DownloadStationClient,
        "_http",
        lambda self, path, params, files=None, post=False: answers.pop(0),
    )
    c = download_station.DownloadStationClient("http://nas:5000", "me", "pw")
    assert c.list() == []
    assert c._sid == "s2"


# ---------- Flood ----------


def test_flood_add_torrent_file_and_magnet(monkeypatch):
    calls = []
    monkeypatch.setattr(flood, "fetch_torrent", _fetch_torrent)
    monkeypatch.setattr(
        flood.FloodClient, "_request", lambda self, m, p, json=None: calls.append((m, p, json))
    )
    c = flood.FloodClient("http://flood.test", "me", "pw", destination="/dl/arcadarr")
    assert c.add("http://prowlarr/dl/1") == HASH
    m, path, body = calls[0]
    assert path == "/api/torrents/add-files"
    assert base64.b64decode(body["files"][0]) == TORRENT
    assert body["tags"] == ["arcadarr"] and body["destination"] == "/dl/arcadarr"
    assert c.add(MAGNET) == "ab" * 20
    assert calls[1][1] == "/api/torrents/add-urls"


def test_flood_list_and_remove(monkeypatch):
    data = {
        "torrents": {
            HASH.upper(): {
                "hash": HASH.upper(),
                "name": "Game.nes",
                "percentComplete": 100,
                "status": ["seeding", "complete"],
                "directory": "/dl",
                "sizeBytes": 10,
                "bytesDone": 10,
                "tags": ["arcadarr"],
            },
            "AA": {"hash": "AA", "name": "x", "percentComplete": 5, "status": ["downloading"], "tags": []},
        }
    }
    calls = []

    def fake(self, method, path, json=None):
        calls.append((method, path, json))
        return data if method == "GET" else None

    monkeypatch.setattr(flood.FloodClient, "_request", fake)
    c = flood.FloodClient("http://flood.test", "me", "pw")
    jobs = c.list()
    assert [j.info_hash for j in jobs] == [HASH]
    assert jobs[0].state == "seeding" and jobs[0].progress == 1.0
    c.remove(HASH, delete_files=True)
    assert calls[-1] == ("POST", "/api/torrents/delete", {"hashes": [HASH.upper()], "deleteData": True})


def test_flood_signs_in_with_cookie(monkeypatch):
    seen = []

    def handler(request: httpx.Request):
        seen.append(request.url.path)
        if request.url.path == "/api/auth/authenticate":
            return httpx.Response(200, json={"success": True}, headers={"set-cookie": "jwt=abc; Path=/"})
        assert request.headers.get("cookie") == "jwt=abc"
        return httpx.Response(200, json={"isConnected": True})

    real = httpx.Client
    monkeypatch.setattr(
        flood.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    ok, _ = flood.FloodClient("http://flood.test", "me", "pw").test_connection()
    assert ok and seen == ["/api/auth/authenticate", "/api/client/connection-test"]


# ---------- aria2 ----------


def test_aria2_add_sends_secret_and_returns_hash(monkeypatch):
    bodies = []

    def handler(request: httpx.Request):
        import json

        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"result": "2089b05ecca3d829"})

    real = httpx.Client
    monkeypatch.setattr(
        aria2.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    monkeypatch.setattr(aria2, "fetch_torrent", _fetch_torrent)
    c = aria2.Aria2Client("http://aria.test:6800", secret="s3cret", directory="/dl")
    assert c.url == "http://aria.test:6800/jsonrpc"
    assert c.add(MAGNET) == "ab" * 20
    assert bodies[0]["method"] == "aria2.addUri"
    assert bodies[0]["params"] == ["token:s3cret", [MAGNET], {"dir": "/dl"}]
    assert c.add("http://prowlarr/dl/1") == HASH
    assert bodies[1]["method"] == "aria2.addTorrent"


def test_aria2_list_skips_metadata_tasks(monkeypatch):
    active = [
        {
            "gid": "g2",
            "status": "active",
            "totalLength": "10",
            "completedLength": "10",
            "dir": "/dl",
            "infoHash": HASH,
            "bittorrent": {"info": {"name": "Game.nes"}},
            "numSeeders": "3",
        }
    ]
    stopped = [
        {"gid": "g1", "status": "complete", "infoHash": HASH, "bittorrent": {}, "followedBy": ["g2"]},
        {
            "gid": "g3",
            "status": "complete",
            "totalLength": "5",
            "completedLength": "5",
            "dir": "/dl",
            "files": [{"path": "/dl/file.zip"}],
        },
    ]

    def fake(self, method, *params):
        return {"aria2.tellActive": active, "aria2.tellWaiting": [], "aria2.tellStopped": stopped}[method]

    monkeypatch.setattr(aria2.Aria2Client, "_call", fake)
    jobs = {j.info_hash: j for j in aria2.Aria2Client("http://a").list()}
    assert set(jobs) == {HASH, "g3"}
    assert jobs[HASH].state == "seeding" and jobs[HASH].name == "Game.nes" and jobs[HASH].seeders == 3
    assert jobs["g3"].state == "completed" and jobs["g3"].name == "file.zip"


def test_aria2_remove_by_hash(monkeypatch):
    calls = []

    def fake(self, method, *params):
        calls.append((method, params))
        if method == "aria2.tellActive":
            return [{"gid": "g2", "status": "active", "infoHash": HASH}]
        return []

    monkeypatch.setattr(aria2.Aria2Client, "_call", fake)
    aria2.Aria2Client("http://a").remove(HASH)
    assert ("aria2.forceRemove", ("g2",)) in calls


def test_aria2_bad_secret_message(monkeypatch):
    def handler(request):
        return httpx.Response(400, json={"error": {"code": 1, "message": "Unauthorized"}})

    real = httpx.Client
    monkeypatch.setattr(
        aria2.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    ok, msg = aria2.Aria2Client("http://a", secret="wrong").test_connection()
    assert not ok and "secret" in msg


# ---------- blackhole folders ----------


@pytest.fixture
def folders(tmp_path):
    watch, done = tmp_path / "watch", tmp_path / "done"
    watch.mkdir()
    done.mkdir()
    return watch, done


def _age(path, seconds=3600):
    t = time.time() - seconds
    os.utime(path, (t, t))


def test_torrent_blackhole_round_trip(folders, monkeypatch):
    watch, done = folders
    monkeypatch.setattr(blackhole, "fetch_torrent", _fetch_torrent)
    c = blackhole.TorrentBlackholeClient(str(watch), str(done))
    assert c.test_connection()[0]
    assert c.add("http://prowlarr/dl/1") == HASH
    assert (watch / "Game.nes.torrent").read_bytes() == TORRENT

    (job,) = c.list()
    assert job.info_hash == HASH and job.state == "queued" and job.progress == 0.0

    (done / "Game.nes").write_bytes(b"x" * 10)
    (job,) = c.list()
    assert job.state == "downloading"  # still being written

    _age(done / "Game.nes")
    (job,) = c.list()
    assert job.state == "completed" and job.progress == 1.0
    assert job.content_path == str(done / "Game.nes") and job.size_bytes == 10

    c.remove(HASH, delete_files=True)
    assert c.list() == [] and not (done / "Game.nes").exists()


def test_torrent_blackhole_magnets(folders):
    watch, done = folders
    c = blackhole.TorrentBlackholeClient(str(watch), str(done))
    assert c.add(MAGNET) == "ab" * 20
    assert (watch / "Some Game.magnet").read_text() == MAGNET
    off = blackhole.TorrentBlackholeClient(str(watch), str(done), save_magnet_files=False)
    with pytest.raises(blackhole.DownloadRefused):
        off.add(MAGNET)


def test_torrent_blackhole_from_config(folders):
    watch, done = folders
    assert blackhole.TorrentBlackholeClient.from_config() is None
    runtime_config.set_value(blackhole.TORRENT_WATCH_KEY, str(watch))
    runtime_config.set_value(blackhole.TORRENT_DONE_KEY, str(done))
    runtime_config.set_value(blackhole.TORRENT_MAGNET_KEY, "false")
    c = blackhole.TorrentBlackholeClient.from_config()
    assert c is not None and c.save_magnet_files is False


def test_blackhole_test_connection_missing_folder(tmp_path):
    ok, msg = blackhole.TorrentBlackholeClient(str(tmp_path / "nope"), str(tmp_path)).test_connection()
    assert not ok and "Watch folder" in msg


def test_blackhole_remove_never_leaves_completed_folder(folders):
    watch, done = folders
    c = blackhole.UsenetBlackholeClient(str(watch), str(done))
    c._remember("nzb-x", "..", watch / "x.nzb")
    c.remove("nzb-x", delete_files=True)
    assert done.exists()


def test_usenet_blackhole_round_trip(folders, monkeypatch):
    watch, done = folders
    nzb = b'<?xml version="1.0"?>\n<nzb xmlns="http://www.newzbin.com/DTD/2003/nzb"></nzb>'

    def handler(request):
        return httpx.Response(
            200, content=nzb, headers={"content-disposition": 'attachment; filename="Game (USA).nzb"'}
        )

    real = httpx.Client
    monkeypatch.setattr(blackhole, "_fetch_client", lambda: real(transport=httpx.MockTransport(handler)))
    c = blackhole.UsenetBlackholeClient(str(watch), str(done))
    job_id = c.add("http://prowlarr/1/download?apikey=x")
    assert job_id.startswith("nzb-")
    assert (watch / "Game (USA).nzb").read_bytes() == nzb
    folder = done / "Game (USA)"
    folder.mkdir()
    (folder / "game.zip").write_bytes(b"z" * 5)
    _age(folder / "game.zip")
    _age(folder)
    (job,) = c.list()
    assert job.state == "completed" and job.size_bytes == 5


def test_usenet_blackhole_refuses_non_nzb(folders, monkeypatch):
    watch, done = folders
    real = httpx.Client
    monkeypatch.setattr(
        blackhole,
        "_fetch_client",
        lambda: real(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"<html>login</html>"))
        ),
    )
    with pytest.raises(blackhole.DownloadRefused):
        blackhole.UsenetBlackholeClient(str(watch), str(done)).add("http://x/1")
    with pytest.raises(blackhole.DownloadRefused):
        blackhole.UsenetBlackholeClient(str(watch), str(done)).add(MAGNET)


def test_queue_watcher_imports_from_blackhole(folders, monkeypatch, client):
    """End to end: a finished blackhole download is matched to its grab."""
    from arcadarr.db import SessionLocal
    from arcadarr.models import Grab, GrabStatus
    from arcadarr.services import queue_watcher

    watch, done = folders
    runtime_config.set_value(blackhole.TORRENT_WATCH_KEY, str(watch))
    runtime_config.set_value(blackhole.TORRENT_DONE_KEY, str(done))
    monkeypatch.setattr(blackhole, "fetch_torrent", _fetch_torrent)
    bh = download.get_active_client()
    assert bh.name == "torrent_blackhole"
    info_hash = bh.add("http://prowlarr/dl/1")
    (done / "Game.nes").write_bytes(b"N" * 10)
    _age(done / "Game.nes")

    imported = []
    monkeypatch.setattr(queue_watcher, "import_grab", lambda s, grab, path: imported.append(path) or object())
    g = client.post("/api/games", json={"title": "Game", "platform_slug": "nes"}).json()
    with SessionLocal() as s:
        s.add(
            Grab(
                game_id=g["id"],
                indexer_name="pubix",
                release_title="Game.nes",
                release_url="http://x",
                info_hash=info_hash,
                size_bytes=10,
                status=GrabStatus.GRABBED,
            )
        )
        s.commit()
    result = queue_watcher.run_queue_watcher()
    assert result["imported"] == 1
    assert str(imported[0]) == str(done / "Game.nes")
