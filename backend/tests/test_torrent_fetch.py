"""Fetching .torrent files ourselves, reading their info hash, and refusals."""

from __future__ import annotations

import base64
import hashlib

import httpx
import pytest

from arcadarr import runtime_config
from arcadarr.download import qbittorrent
from arcadarr.download.qbittorrent import (
    DownloadRefused,
    QBittorrentClient,
    _info_hash_from_magnet,
    fetch_torrent,
)
from arcadarr.download.torrentfile import looks_like_torrent, torrent_info_hash

INFO = b"d6:lengthi10e4:name5:a.bin12:piece lengthi16384e6:pieces20:" + b"p" * 20 + b"e"
TORRENT = b"d8:announce13:http://tr/ann4:info" + INFO + b"e"
HASH = hashlib.sha1(INFO).hexdigest()


def test_info_hash_is_sha1_of_the_info_dictionary():
    assert torrent_info_hash(TORRENT) == HASH
    assert looks_like_torrent(TORRENT)


def test_pure_v2_torrent_uses_truncated_sha256():
    info = b"d9:file treede12:meta versioni2e4:name1:x12:piece lengthi16384ee"
    data = b"d4:info" + info + b"e"
    assert torrent_info_hash(data) == hashlib.sha256(info).hexdigest()[:40]


def test_html_is_not_a_torrent():
    assert not looks_like_torrent(b"<html>VIP only</html>")
    assert not looks_like_torrent(b"")


def test_base32_magnet_hash():
    raw = bytes(range(20))
    b32 = base64.b32encode(raw).decode()
    assert _info_hash_from_magnet(f"magnet:?xt=urn:btih:{b32}&dn=x") == raw.hex()
    assert _info_hash_from_magnet("magnet:?dn=nohash") is None
    assert _info_hash_from_magnet("https://example/x.torrent") is None


# ---------- fetch_torrent ----------


def _serve(monkeypatch, handler):
    monkeypatch.setattr(
        qbittorrent,
        "_fetch_client",
        lambda: httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False),
    )


def test_fetch_returns_torrent_bytes(monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(200, content=TORRENT))
    assert fetch_torrent("http://prowlarr/dl/1") == ("torrent", TORRENT)


def test_fetch_follows_redirects_and_returns_magnets(monkeypatch):
    def handler(req):
        if req.url.path == "/dl/1":
            return httpx.Response(302, headers={"location": "/dl/2"})
        return httpx.Response(302, headers={"location": "magnet:?xt=urn:btih:" + "a" * 40})

    _serve(monkeypatch, handler)
    kind, payload = fetch_torrent("http://prowlarr/dl/1")
    assert kind == "magnet"
    assert payload.startswith("magnet:")


def test_refusal_carries_the_reason_without_query_strings(monkeypatch):
    page = "<html><style>x{}</style><p>Torrent is VIP only</p> see https://ix/dl?apikey=SECRET</html>"
    _serve(monkeypatch, lambda req: httpx.Response(406, text=page))
    with pytest.raises(DownloadRefused) as err:
        fetch_torrent("http://prowlarr/dl/1?apikey=SECRET")
    msg = str(err.value)
    assert "HTTP 406" in msg
    assert "VIP only" in msg
    assert "SECRET" not in msg


def test_not_a_torrent_is_refused(monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(200, text="<html>Login required</html>"))
    with pytest.raises(DownloadRefused, match="not a torrent file: Login required"):
        fetch_torrent("http://prowlarr/dl/1")


def test_redirect_loop_gives_up(monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(302, headers={"location": "/again"}))
    with pytest.raises(DownloadRefused, match="too many times"):
        fetch_torrent("http://prowlarr/dl/1")


# ---------- QBittorrentClient.add ----------


class _Res:
    def __init__(self, text="Ok.", rows=None):
        self.text = text
        self._rows = rows or []

    def json(self):
        return self._rows


def _qb(monkeypatch, add_text="Ok.", present=False):
    runtime_config.set_value("download_clients.qbittorrent.url", "http://qb.test")
    calls = []

    def fake_request(self, method, path, **kw):
        calls.append((method, path, kw))
        if path == "/api/v2/torrents/add":
            return _Res(add_text)
        return _Res(rows=[{"hash": HASH}] if present else [])

    monkeypatch.setattr(QBittorrentClient, "_request", fake_request)
    return QBittorrentClient.from_config(), calls


def test_add_link_uploads_the_file_and_returns_its_hash(client, monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(200, content=TORRENT))
    qb, calls = _qb(monkeypatch)
    assert qb.add("http://prowlarr/dl/1") == HASH
    method, path, kw = calls[0]
    assert (method, path) == ("POST", "/api/v2/torrents/add")
    assert kw["files"]["torrents"][1] == TORRENT
    assert kw["data"]["category"] == "arcadarr"
    assert "urls" not in kw["data"]


def test_add_link_that_redirects_to_a_magnet_sends_the_magnet(client, monkeypatch):
    magnet = "magnet:?xt=urn:btih:" + "b" * 40
    _serve(monkeypatch, lambda req: httpx.Response(302, headers={"location": magnet}))
    qb, calls = _qb(monkeypatch)
    assert qb.add("http://prowlarr/dl/1") == "b" * 40
    assert calls[0][2]["data"]["urls"] == magnet


def test_add_already_in_qbittorrent_counts_as_added(client, monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(200, content=TORRENT))
    qb, _ = _qb(monkeypatch, add_text="Fails.", present=True)
    assert qb.add("http://prowlarr/dl/1") == HASH


def test_add_rejected_by_qbittorrent_raises(client, monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(200, content=TORRENT))
    qb, _ = _qb(monkeypatch, add_text="Fails.", present=False)
    with pytest.raises(DownloadRefused, match="rejected the torrent file"):
        qb.add("http://prowlarr/dl/1")


def test_refused_download_is_recorded_on_a_failed_grab(client, monkeypatch):
    """The grab sweep keeps the indexer's reason on the failed grab."""
    from arcadarr.db import SessionLocal
    from arcadarr.indexers.prowlarr import KEY_KEY, URL_KEY, ProwlarrIndexer
    from arcadarr.models import Grab, GrabStatus
    from arcadarr.services import grab_sweep, indexer_registry

    indexer_registry.clear_cache()
    runtime_config.set_value(URL_KEY, "http://prowlarr.test")
    runtime_config.set_value(KEY_KEY, "k")
    monkeypatch.setattr(
        ProwlarrIndexer, "_get",
        lambda self, p, params=None: [{"title": "Mario (USA)", "downloadUrl": "http://prowlarr/dl/9",
                                       "size": 1, "seeders": 5}],
    )
    _serve(monkeypatch, lambda req: httpx.Response(406, text="<p>Torrent is VIP only</p>"))
    _qb(monkeypatch)

    client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"})
    grab_sweep.run_grab_sweep(pacing_seconds=0)
    indexer_registry.clear_cache()

    with SessionLocal() as s:
        grab = s.query(Grab).one()
    assert grab.status == GrabStatus.FAILED
    assert "HTTP 406" in grab.failure_reason
    assert "VIP only" in grab.failure_reason
