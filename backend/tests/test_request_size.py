"""No request body over 1 MB is read, signed in or not. The uploads and a
few routes that take whole lists have their own limits, set just above
each route's own check so its own words still answer first."""

from __future__ import annotations

import json

from arcadarr import security
from arcadarr.api import extras, lists
from arcadarr.main import MAX_BODY

MB = 1024 * 1024


def _big_login(n: int) -> bytes:
    return b'{"password": "' + b"x" * n + b'"}'


def _pieces(total: int):
    """A body sent in pieces, with no length given beforehand."""
    sent = 0
    while sent < total:
        yield b"x" * 65536
        sent += 65536


def test_no_body_over_a_megabyte_is_read_before_sign_in(client):
    """Anyone who could reach Arcadarr could send a body of any size to the
    sign-in route, and it was kept in memory whole."""
    assert MAX_BODY == MB
    r = client.post(
        "/api/security/login", content=_big_login(MB + 10), headers={"content-type": "application/json"}
    )
    assert r.status_code == 413
    r = client.post(
        "/api/security/login", content=_pieces(3 * MB), headers={"content-type": "application/json"}
    )
    assert r.status_code == 413
    # The same once a password is set and sign-in is on.
    security.set_password("correctpassword")
    security.set_auth_required(True)
    r = client.post(
        "/api/security/login", content=_big_login(2 * MB), headers={"content-type": "application/json"}
    )
    assert r.status_code == 413
    r = client.post(
        "/api/security/login", content=_pieces(2 * MB), headers={"content-type": "application/json"}
    )
    assert r.status_code == 413
    # Everyday requests are far smaller and go through as before.
    assert client.post("/api/security/login", json={"password": "wrong-password"}).status_code == 401
    assert client.post("/api/security/login", json={"password": "correctpassword"}).status_code == 200


def test_every_other_route_has_the_limit(client):
    r = client.put(
        "/api/settings", content=b"{" + b" " * (2 * MB) + b"}", headers={"content-type": "application/json"}
    )
    assert r.status_code == 413
    r = client.post("/api/collections", content=_pieces(2 * MB), headers={"content-type": "application/json"})
    assert r.status_code == 413


def _two_mb_png() -> bytes:
    return b"\x89PNG\r\n\x1a\n" + b"\0" * (2 * MB)


def test_the_uploads_work_at_their_real_size(client, sample_game):
    gid = sample_game.id
    png = _two_mb_png()
    r = client.post(f"/api/games/{gid}/cover", files={"file": ("box.png", png, "image/png")})
    assert r.status_code == 200, r.text
    r = client.post(
        f"/api/games/{gid}/artwork", params={"kind": "fanart"}, files={"file": ("fan.png", png, "image/png")}
    )
    assert r.status_code == 201, r.text
    r = client.post(
        f"/api/games/{gid}/companions",
        params={"kind": "manual"},
        files={"file": ("manual.pdf", b"%PDF" + b"x" * (2 * MB), "application/pdf")},
    )
    assert r.status_code == 201, r.text
    dat = (
        b'<?xml version="1.0"?><datafile><header><name>Test</name></header>'
        + b" " * (2 * MB)
        + b"</datafile>"
    )
    r = client.post("/api/system/dats/upload", files={"file": ("test.dat", dat, "text/xml")})
    assert r.status_code == 200, r.text
    # These answer about what's in the file, not its size.
    big = b"x" * (2 * MB)
    for path in ("/api/system/backups/restore-upload", "/api/moving-over/esde", "/api/moving-over/launchbox"):
        r = client.post(path, files={"file": ("big.zip", big, "application/zip")})
        assert r.status_code != 413, (path, r.text)


def test_whole_lists_fit(client, sample_platform):
    rows = [{"title": f"Game number {i}", "platform_slug": sample_platform.slug} for i in range(30_000)]
    body = json.dumps({"games": rows, "dry_run": True}).encode()
    assert MB < len(body) < lists.IMPORT_MAX_BYTES
    r = client.post("/api/lists/import", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 200, r.text
    # A selection of a whole big library: padded here, since a long id list
    # is just as many bytes.
    ids = b'{"ids": [1, 2, 3], "action": "monitor"' + b" " * (2 * MB) + b"}"
    r = client.post("/api/games/bulk", content=ids, headers={"content-type": "application/json"})
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/lists/import",
        content=b'{"games": [' + b" " * lists.IMPORT_MAX_BYTES + b"]}",
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413


def test_a_files_own_limit_answers_first(client, sample_game):
    """Past a file's own limit the route says so in its own words; the
    route's limit sits just above it."""
    r = client.post(
        f"/api/games/{sample_game.id}/companions",
        params={"kind": "manual"},
        files={"file": ("manual.pdf", b"x" * (extras.MAX_BYTES + 1), "application/pdf")},
    )
    assert r.status_code == 400
    assert "File exceeds" in r.json()["detail"]
