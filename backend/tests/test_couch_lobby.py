"""Two-player lobbies and the netplay relay (api/couch_lobby.py)."""

from __future__ import annotations

import json
import struct
import time

import pytest
from sqlalchemy import select

from arcadarr.api import couch_lobby
from arcadarr.config import settings
from arcadarr.models import CouchDevice, Edition, Game, Platform
from arcadarr.services import couch_devices


@pytest.fixture(autouse=True)
def _fresh_store():
    couch_lobby.reset()
    yield
    couch_lobby.reset()


@pytest.fixture
def key(client, monkeypatch):
    monkeypatch.setenv("ARCADARR_DISABLE_RATE_LIMIT", "1")
    from arcadarr.services import api_keys

    plaintext = api_keys.create_key("lobby-test")["key"]
    client.headers["X-Api-Key"] = plaintext
    return plaintext


def _game(session, slug="nes", title="Contra", data=b"NES-ROM") -> Game:
    p = session.scalar(select(Platform).where(Platform.slug == slug))
    g = Game(title=title, slug=title.lower(), platform_id=p.id)
    session.add(g)
    session.flush()
    path = settings.library_dir / slug / f"{title}.nes"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    session.add(Edition(game_id=g.id, file_path=str(path), file_size=len(data)))
    session.commit()
    return g


def _profile(client, name: str) -> int:
    r = client.post("/api/couch/profiles", json={"name": name, "color": "#3366ff"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _create(client, session, host="Alex", title="Contra"):
    g = _game(session, title=title)
    pid = _profile(client, host)
    r = client.post("/api/couch/lobbies", json={"game_id": g.id, "profile_id": pid})
    assert r.status_code == 201, r.text
    return r.json(), g


def _join(client, lobby_id, name="Guest"):
    pid = _profile(client, name)
    r = client.post(f"/api/couch/lobbies/{lobby_id}/join", json={"profile_id": pid})
    assert r.status_code == 200, r.text
    return r.json()


def _ws(client, lobby_id, token, *, api_key=None):
    """Open a lobby socket and send hello. The client's X-Api-Key header
    goes along unless the test removed it."""
    ws = client.websocket_connect(f"/api/couch/lobbies/{lobby_id}/ws")
    conn = ws.__enter__()
    hello = {"type": "hello", "seat_token": token}
    if api_key is not None:
        hello["api_key"] = api_key
    conn.send_text(json.dumps(hello))
    return ws, conn


def _wait_for(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def _close_code(conn) -> int:
    """Read until the server closes; the close code."""
    for _ in range(10):
        msg = conn.receive()
        if msg["type"] == "websocket.close":
            return msg["code"]
    raise AssertionError("socket never closed")


# ---------- REST ----------


def test_rest_needs_a_key(client, session, monkeypatch):
    monkeypatch.setenv("ARCADARR_DISABLE_RATE_LIMIT", "1")
    for method, path, body in [
        ("get", "/api/couch/lobbies", None),
        ("post", "/api/couch/lobbies", {"game_id": 1, "profile_id": 1}),
        ("get", "/api/couch/lobbies/abc", None),
        ("post", "/api/couch/lobbies/abc/join", {"profile_id": 1}),
        ("post", "/api/couch/lobbies/abc/leave", {"seat_token": "x" * 20}),
    ]:
        assert client.request(method, path, json=body).status_code == 401, path


def test_create_list_join(client, key, session):
    made, g = _create(client, session)
    assert made["role"] == "p1" and len(made["seat_token"]) >= 16
    lid = made["lobby_id"]
    listed = client.get("/api/couch/lobbies").json()
    assert [lb["id"] for lb in listed] == [lid]
    lb = listed[0]
    assert lb["status"] == "waiting" and lb["guest"] is None
    assert lb["host"]["name"] == "Alex" and lb["host"]["color"] == "#3366ff"
    assert lb["game"]["id"] == g.id and lb["game"]["title"] == "Contra" and lb["game"]["system"] == "nes"
    assert lb["game"]["file"]["size"] == len(b"NES-ROM") and len(lb["game"]["file"]["sha1"]) == 40
    assert "seat_token" not in json.dumps(listed)

    joined = _join(client, lid)
    assert joined["role"] == "p2" and joined["seat_token"] != made["seat_token"]
    assert joined["lobby"]["status"] == "full" and joined["lobby"]["guest"]["name"] == "Guest"
    # Full lobbies leave the list, and a second joiner is turned away.
    assert client.get("/api/couch/lobbies").json() == []
    assert client.get(f"/api/couch/lobbies/{lid}").json()["status"] == "full"
    pid = _profile(client, "Third")
    assert client.post(f"/api/couch/lobbies/{lid}/join", json={"profile_id": pid}).status_code == 409


def test_create_and_join_errors(client, key, session):
    g = _game(session)
    pid = _profile(client, "Alex")
    assert client.post("/api/couch/lobbies", json={"game_id": 9999, "profile_id": pid}).status_code == 404
    assert client.post("/api/couch/lobbies", json={"game_id": g.id, "profile_id": 9999}).status_code == 404
    assert client.post("/api/couch/lobbies/nope/join", json={"profile_id": pid}).status_code == 404
    assert client.get("/api/couch/lobbies/nope").status_code == 404


def test_too_many_lobbies(client, key, session, monkeypatch):
    monkeypatch.setattr(couch_lobby, "MAX_LOBBIES", 1)
    made, g = _create(client, session)
    pid = _profile(client, "Other")
    r = client.post("/api/couch/lobbies", json={"game_id": g.id, "profile_id": pid})
    assert r.status_code == 429


def test_leave(client, key, session):
    made, _ = _create(client, session)
    lid = made["lobby_id"]
    r = client.post(f"/api/couch/lobbies/{lid}/leave", json={"seat_token": "wrong-token-0123456789"})
    assert r.status_code == 403
    r = client.post(f"/api/couch/lobbies/{lid}/leave", json={"seat_token": made["seat_token"]})
    assert r.status_code == 204
    assert client.get(f"/api/couch/lobbies/{lid}").status_code == 404
    # Leaving twice is fine.
    r = client.post(f"/api/couch/lobbies/{lid}/leave", json={"seat_token": made["seat_token"]})
    assert r.status_code == 204


def test_host_never_connecting_expires(client, key, session, monkeypatch):
    made, _ = _create(client, session)
    monkeypatch.setattr(couch_lobby, "HOST_CONNECT_GRACE", 0.0)
    assert client.get("/api/couch/lobbies").json() == []
    assert client.get(f"/api/couch/lobbies/{made['lobby_id']}").status_code == 404


def test_idle_lobby_expires_and_tells_the_host(client, key, session, monkeypatch):
    made, _ = _create(client, session)
    ws, host = _ws(client, made["lobby_id"], made["seat_token"])
    try:
        assert host.receive_json()["type"] == "welcome"
        monkeypatch.setattr(couch_lobby, "IDLE_TTL", 0.0)
        assert client.get("/api/couch/lobbies").json() == []
        assert host.receive_json() == {"type": "lobby_closed", "reason": "expired"}
        assert _close_code(host) == 1000
    finally:
        ws.__exit__(None, None, None)


# ---------- WebSocket ----------


def test_two_players_relay(client, key, session):
    made, _ = _create(client, session)
    lid = made["lobby_id"]
    ws1, p1 = _ws(client, lid, made["seat_token"])
    try:
        welcome = p1.receive_json()
        assert welcome["type"] == "welcome" and welcome["role"] == "p1"
        assert welcome["peer_connected"] is False
        assert welcome["limits"]["max_binary"] == couch_lobby.MAX_BINARY_BYTES
        joined = _join(client, lid)
        ws2, p2 = _ws(client, lid, joined["seat_token"])
        try:
            w2 = p2.receive_json()
            assert w2["role"] == "p2" and w2["peer_connected"] is True
            assert p2.receive_json() == {
                "type": "peer_joined",
                "role": "p1",
                "player": made["lobby"]["host"],
            }
            pj = p1.receive_json()
            assert pj["type"] == "peer_joined" and pj["role"] == "p2" and pj["player"]["name"] == "Guest"

            # Binary input frames go across untouched, both ways.
            frame = struct.pack(">BIH", 0x01, 42, 0x0081)
            p1.send_bytes(frame)
            assert p2.receive_bytes() == frame
            p2.send_bytes(struct.pack(">BIH", 0x01, 42, 0x0100))
            assert p1.receive_bytes() == struct.pack(">BIH", 0x01, 42, 0x0100)
            # A 64 KiB state chunk fits.
            chunk = struct.pack(">BHHH", 0x10, 1, 0, 1) + bytes(65_536)
            p1.send_bytes(chunk)
            assert p2.receive_bytes() == chunk
            # Text control messages too.
            p1.send_text(json.dumps({"type": "start", "frame": 0, "delay": 2}))
            assert p2.receive_json() == {"type": "start", "frame": 0, "delay": 2}
            # Ping is answered by the server, not relayed.
            p2.send_text(json.dumps({"type": "ping", "t": 7}))
            assert p2.receive_json() == {"type": "pong", "t": 7}
            # Reserved and malformed text is refused, not relayed.
            p1.send_text(json.dumps({"type": "peer_left"}))
            assert p1.receive_json()["code"] == "reserved"
            p1.send_text("not json")
            assert p1.receive_json()["code"] == "bad_message"
            p1.send_text(json.dumps({"type": "pause", "frame": 50}))
            assert p2.receive_json() == {"type": "pause", "frame": 50}

            # A second socket for a seat already in use is refused.
            ws3, dup = _ws(client, lid, joined["seat_token"])
            try:
                assert dup.receive_json()["code"] == couch_lobby.CLOSE_SEAT_TAKEN
                assert _close_code(dup) == couch_lobby.CLOSE_SEAT_TAKEN
            finally:
                ws3.__exit__(None, None, None)
        finally:
            ws2.__exit__(None, None, None)
        # Player 2 went: player 1 hears it, and the lobby is closed.
        left = p1.receive_json()
        assert left["type"] == "peer_left" and left["role"] == "p2"
        assert p1.receive_json() == {"type": "lobby_closed", "reason": "guest_left"}
        assert _close_code(p1) == 1000
        assert client.get(f"/api/couch/lobbies/{lid}").status_code == 404
    finally:
        ws1.__exit__(None, None, None)


def test_host_leaving_by_rest_tells_the_guest(client, key, session):
    made, _ = _create(client, session)
    lid = made["lobby_id"]
    ws1, p1 = _ws(client, lid, made["seat_token"])
    joined = _join(client, lid)
    ws2, p2 = _ws(client, lid, joined["seat_token"])
    try:
        assert p1.receive_json()["type"] == "welcome"
        assert p2.receive_json()["type"] == "welcome"
        assert p2.receive_json()["type"] == "peer_joined"
        r = client.post(f"/api/couch/lobbies/{lid}/leave", json={"seat_token": made["seat_token"]})
        assert r.status_code == 204
        assert p2.receive_json() == {"type": "peer_left", "role": "p1", "reason": "left"}
        assert p2.receive_json() == {"type": "lobby_closed", "reason": "host_left"}
        assert _close_code(p2) == 1000
    finally:
        ws2.__exit__(None, None, None)
        ws1.__exit__(None, None, None)


def test_host_socket_dropping_closes_a_waiting_lobby(client, key, session):
    made, _ = _create(client, session)
    lid = made["lobby_id"]
    ws1, p1 = _ws(client, lid, made["seat_token"])
    assert p1.receive_json()["type"] == "welcome"
    ws1.__exit__(None, None, None)
    assert _wait_for(lambda: client.get(f"/api/couch/lobbies/{lid}").status_code == 404)
    assert client.get("/api/couch/lobbies").json() == []


def test_socket_auth(client, key, session):
    made, _ = _create(client, session)
    lid = made["lobby_id"]
    del client.headers["X-Api-Key"]
    # No key anywhere.
    ws, conn = _ws(client, lid, made["seat_token"])
    try:
        assert conn.receive_json()["code"] == couch_lobby.CLOSE_AUTH
        assert _close_code(conn) == couch_lobby.CLOSE_AUTH
    finally:
        ws.__exit__(None, None, None)
    # A wrong key in hello.
    ws, conn = _ws(client, lid, made["seat_token"], api_key="not-a-real-key-at-all")
    try:
        assert _close_code(conn) == couch_lobby.CLOSE_AUTH
    finally:
        ws.__exit__(None, None, None)
    # The key in hello works when the header can't be set.
    ws, conn = _ws(client, lid, made["seat_token"], api_key=key)
    try:
        assert conn.receive_json()["role"] == "p1"
    finally:
        ws.__exit__(None, None, None)


def test_linked_tv_key_works_on_the_socket(client, key, session):
    made, _ = _create(client, session)
    tv_key = couch_devices.new_key()
    session.add(CouchDevice(name="Den TV", key_hash=couch_devices.hash_key(tv_key)))
    session.commit()
    client.headers["X-Api-Key"] = tv_key
    ws, conn = _ws(client, made["lobby_id"], made["seat_token"])
    try:
        assert conn.receive_json()["role"] == "p1"
    finally:
        ws.__exit__(None, None, None)


def test_bad_hello_and_wrong_seat(client, key, session):
    made, _ = _create(client, session)
    lid = made["lobby_id"]
    with client.websocket_connect(f"/api/couch/lobbies/{lid}/ws") as conn:
        conn.send_bytes(b"\x01\x00")
        assert _close_code(conn) == couch_lobby.CLOSE_BAD_HELLO
    ws, conn = _ws(client, lid, "someone-elses-seat-token-123")
    try:
        assert _close_code(conn) == couch_lobby.CLOSE_NOT_FOUND
    finally:
        ws.__exit__(None, None, None)
    ws, conn = _ws(client, "no-such-lobby", made["seat_token"])
    try:
        assert _close_code(conn) == couch_lobby.CLOSE_NOT_FOUND
    finally:
        ws.__exit__(None, None, None)


def test_message_limits(client, key, session, monkeypatch):
    made, _ = _create(client, session)
    lid = made["lobby_id"]
    ws, conn = _ws(client, lid, made["seat_token"])
    try:
        assert conn.receive_json()["type"] == "welcome"
        conn.send_bytes(bytes(couch_lobby.MAX_BINARY_BYTES + 1))
        assert _close_code(conn) == couch_lobby.CLOSE_TOO_BIG
    finally:
        ws.__exit__(None, None, None)

    made, _ = _create(client, session, host="Rate", title="Gradius")
    monkeypatch.setattr(couch_lobby, "MSG_BURST", 3.0)
    monkeypatch.setattr(couch_lobby, "MSG_RATE", 0.001)
    ws, conn = _ws(client, made["lobby_id"], made["seat_token"])
    try:
        assert conn.receive_json()["type"] == "welcome"
        for _ in range(4):
            conn.send_bytes(b"\x01\x00\x00\x00\x01\x00\x00")
        assert _close_code(conn) == couch_lobby.CLOSE_RATE
    finally:
        ws.__exit__(None, None, None)


def test_seat_tokens_never_in_logs(client, key, session, caplog):
    made, _ = _create(client, session)
    ws, conn = _ws(client, made["lobby_id"], made["seat_token"])
    try:
        assert conn.receive_json()["type"] == "welcome"
    finally:
        ws.__exit__(None, None, None)
    assert made["seat_token"] not in caplog.text
    assert key not in caplog.text


def test_peer_ping_is_relayed_not_answered(client, key, session):
    """The TVs' own round-trip probe goes to the other TV (only "ping" is the server's)."""
    made, _ = _create(client, session)
    lid = made["lobby_id"]
    ws1, p1 = _ws(client, lid, made["seat_token"])
    joined = _join(client, lid)
    ws2, p2 = _ws(client, lid, joined["seat_token"])
    try:
        assert p1.receive_json()["type"] == "welcome"
        assert p1.receive_json()["type"] == "peer_joined"
        assert p2.receive_json()["type"] == "welcome"
        assert p2.receive_json()["type"] == "peer_joined"
        p2.send_text(json.dumps({"type": "peer_ping", "seq": 3}))
        assert p1.receive_json() == {"type": "peer_ping", "seq": 3}
        p1.send_text(json.dumps({"type": "peer_pong", "seq": 3}))
        assert p2.receive_json() == {"type": "peer_pong", "seq": 3}
    finally:
        ws2.__exit__(None, None, None)
        ws1.__exit__(None, None, None)
