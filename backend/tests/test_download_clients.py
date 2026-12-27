"""Per-client tests + registry behavior. HTTP layer mocked throughout."""

from __future__ import annotations

import pytest

from arcadarr import download, runtime_config
from arcadarr.download.deluge import DelugeClient
from arcadarr.download.qbittorrent import QBittorrentClient, _info_hash_from_magnet
from arcadarr.download.sabnzbd import SABnzbdClient
from arcadarr.download.transmission import TransmissionClient


# ---------- registry ----------


def test_clients_registry_keys():
    assert {"qbittorrent", "deluge", "transmission", "sabnzbd"} <= set(download.CLIENTS)


def test_no_active_client_when_nothing_configured():
    assert download.get_active_client() is None


def test_get_active_client_uses_primary_setting():
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    runtime_config.set_value("download_clients.transmission.url", "http://tr.test")
    runtime_config.set_value("download_clients.primary", "transmission")
    active = download.get_active_client()
    assert active is not None
    assert active.name == "transmission"


def test_get_active_falls_back_to_torrent_when_primary_unset():
    runtime_config.set_value("download_clients.transmission.url", "http://tr.test")
    runtime_config.set_value("download_clients.sabnzbd.url", "http://sab.test")
    runtime_config.set_value("download_clients.sabnzbd.api_key", "x")
    # No primary set — torrent client wins over usenet.
    active = download.get_active_client()
    assert active.name == "transmission"


def test_get_active_ignores_invalid_primary():
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    runtime_config.set_value("download_clients.primary", "no-such-client")
    active = download.get_active_client()
    assert active.name == "qbittorrent"


# ---------- qBittorrent ----------


def test_qb_from_config_returns_none_without_url():
    assert QBittorrentClient.from_config() is None


def test_qb_test_connection_returns_version(monkeypatch):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    runtime_config.set_value("download_clients.qbittorrent.username", "admin")
    runtime_config.set_value("download_clients.qbittorrent.password", "pw")
    qb = QBittorrentClient.from_config()

    class FakeRes:
        text = "4.5.0"
        status_code = 200

        def raise_for_status(self):
            pass

    monkeypatch.setattr(QBittorrentClient, "_request", lambda self, *a, **kw: FakeRes())
    ok, msg = qb.test_connection()
    assert ok is True
    assert "4.5.0" in msg


def test_qb_add_extracts_info_hash_from_magnet(monkeypatch):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    qb = QBittorrentClient.from_config()

    class OkRes:
        text = "Ok."

    monkeypatch.setattr(QBittorrentClient, "_request", lambda self, *a, **kw: OkRes())
    h = qb.add(
        "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567&dn=Mario"
    )
    assert h == "0123456789abcdef0123456789abcdef01234567"


def test_qb_list_normalizes_jobs(monkeypatch):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    qb = QBittorrentClient.from_config()

    class FakeRes:
        def raise_for_status(self):
            pass

        def json(self):
            return [{
                "hash": "abc",
                "name": "Mario.z64",
                "progress": 0.5,
                "state": "downloading",
                "save_path": "/dl",
                "size": 1024,
                "downloaded": 512,
                "eta": 60,
                "num_seeds": 8,
            }]

    monkeypatch.setattr(QBittorrentClient, "_request", lambda self, *a, **kw: FakeRes())
    jobs = qb.list()
    assert len(jobs) == 1
    j = jobs[0]
    assert j.info_hash == "abc"
    assert j.progress == 0.5
    assert j.state == "downloading"
    assert j.save_path == "/dl"


def test_info_hash_from_magnet_returns_none_for_non_magnet():
    assert _info_hash_from_magnet("https://x/y.torrent") is None


# ---------- Deluge ----------


def test_deluge_from_config_requires_url():
    runtime_config.set_value("download_clients.deluge.password", "pw")
    assert DelugeClient.from_config() is None


def test_deluge_add_uses_magnet_method(monkeypatch):
    runtime_config.set_value("download_clients.deluge.url", "http://deluge.test")
    runtime_config.set_value("download_clients.deluge.password", "pw")
    d = DelugeClient.from_config()

    captured = []

    def fake_rpc(self, method, params=None):
        captured.append(method)
        if method == "auth.login":
            self._authed = True
            return True
        if method == "core.add_torrent_magnet":
            return "deadbeef"
        return None

    monkeypatch.setattr(DelugeClient, "_rpc", fake_rpc)
    info_hash = d.add("magnet:?xt=urn:btih:abc")
    assert info_hash == "deadbeef"
    assert "core.add_torrent_magnet" in captured


def test_deluge_list_normalizes(monkeypatch):
    runtime_config.set_value("download_clients.deluge.url", "http://deluge.test")
    d = DelugeClient.from_config()

    def fake_rpc(self, method, params=None):
        if method == "auth.login":
            self._authed = True
            return True
        if method == "core.get_torrents_status":
            return {
                "abc": {
                    "name": "Mario.z64",
                    "progress": 50.0,  # Deluge reports 0-100
                    "state": "Downloading",
                    "save_path": "/dl",
                    "total_size": 1024,
                    "all_time_download": 512,
                    "eta": 30,
                    "num_seeds": 5,
                }
            }
        return {}

    monkeypatch.setattr(DelugeClient, "_rpc", fake_rpc)
    jobs = d.list()
    assert len(jobs) == 1
    assert jobs[0].progress == 0.5  # normalized to 0-1
    assert jobs[0].state == "downloading"


# ---------- Transmission ----------


def test_transmission_session_id_retry(monkeypatch):
    runtime_config.set_value("download_clients.transmission.url", "http://tr.test")
    t = TransmissionClient.from_config()

    calls = {"n": 0}

    class FakeRes:
        def __init__(self, status_code, headers=None, body=None):
            self.status_code = status_code
            self.headers = headers or {}
            self._body = body or {}

        def raise_for_status(self):
            if self.status_code >= 400 and self.status_code != 409:
                raise httpx.HTTPStatusError("x", request=None, response=self)

        def json(self):
            return self._body

    import httpx

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def post(self, url, json=None, headers=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return FakeRes(409, headers={"X-Transmission-Session-Id": "tok-123"})
            return FakeRes(200, body={"result": "success", "arguments": {"version": "4.0"}})
        def close(self): pass

    monkeypatch.setattr(t, "_http", lambda: FakeClient())
    args = t._rpc("session-get")
    assert args["version"] == "4.0"
    assert calls["n"] == 2


def test_transmission_add_pulls_hash(monkeypatch):
    runtime_config.set_value("download_clients.transmission.url", "http://tr.test")
    t = TransmissionClient.from_config()

    monkeypatch.setattr(
        TransmissionClient,
        "_rpc",
        lambda self, method, args=None: {"torrent-added": {"hashString": "deadbeef"}},
    )
    h = t.add("magnet:?xt=urn:btih:abc")
    assert h == "deadbeef"


def test_transmission_list_filters_by_label(monkeypatch):
    runtime_config.set_value("download_clients.transmission.url", "http://tr.test")
    t = TransmissionClient.from_config()

    monkeypatch.setattr(
        TransmissionClient,
        "_rpc",
        lambda self, method, args=None: {
            "torrents": [
                {"hashString": "abc", "name": "Mine", "labels": ["arcadarr"],
                 "percentDone": 1.0, "status": 6, "downloadDir": "/d",
                 "totalSize": 100, "haveValid": 100},
                {"hashString": "xyz", "name": "Other", "labels": ["radarr"],
                 "percentDone": 0.5, "status": 4},
            ]
        },
    )
    jobs = t.list()
    assert len(jobs) == 1
    assert jobs[0].name == "Mine"
    assert jobs[0].state == "seeding"


# ---------- SABnzbd ----------


def test_sabnzbd_requires_url_and_key():
    runtime_config.set_value("download_clients.sabnzbd.url", "http://sab.test")
    assert SABnzbdClient.from_config() is None
    runtime_config.set_value("download_clients.sabnzbd.api_key", "k")
    assert SABnzbdClient.from_config() is not None


def test_sabnzbd_add_returns_first_nzo_id(monkeypatch):
    runtime_config.set_value("download_clients.sabnzbd.url", "http://sab.test")
    runtime_config.set_value("download_clients.sabnzbd.api_key", "k")
    sab = SABnzbdClient.from_config()
    monkeypatch.setattr(
        SABnzbdClient, "_request",
        lambda self, params: {"nzo_ids": ["SAB-123", "SAB-456"]},
    )
    assert sab.add("https://example/x.nzb") == "SAB-123"


def test_sabnzbd_list_combines_queue_and_history(monkeypatch):
    runtime_config.set_value("download_clients.sabnzbd.url", "http://sab.test")
    runtime_config.set_value("download_clients.sabnzbd.api_key", "k")
    sab = SABnzbdClient.from_config()

    def fake(self, params):
        if params["mode"] == "queue":
            return {"queue": {"slots": [
                {"nzo_id": "Q1", "filename": "in-flight", "percentage": "50",
                 "status": "Downloading", "mb": 100, "mb_left": 50},
            ]}}
        return {"history": {"slots": [
            {"nzo_id": "H1", "name": "Done", "status": "Completed",
             "storage": "/d/Done", "bytes": 1024},
        ]}}

    monkeypatch.setattr(SABnzbdClient, "_request", fake)
    jobs = sab.list()
    assert len(jobs) == 2
    states = {j.state for j in jobs}
    assert "downloading" in states
    assert "completed" in states
