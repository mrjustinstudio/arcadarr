"""B19 — Releases, companion files, artwork.

These three resources are additive layers on Game; the existing
Game/Edition relationship still works without any of them.
"""

from __future__ import annotations

import io


# ---------- Releases ----------


def test_release_create_list_delete(client, sample_game):
    gid = sample_game.id
    r = client.post(
        f"/api/games/{gid}/releases",
        json={
            "name": "USA — Original",
            "region": "USA",
            "revision": "Rev A",
            "release_date": "1995-08-22",
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    rid = body["id"]
    assert body["edition_count"] == 0

    rows = client.get(f"/api/games/{gid}/releases").json()
    assert len(rows) == 1
    assert rows[0]["name"] == "USA — Original"

    assert client.delete(f"/api/releases/{rid}").status_code == 204
    assert client.get(f"/api/games/{gid}/releases").json() == []


def test_release_create_404_when_game_missing(client):
    r = client.post("/api/games/999999/releases", json={"name": "x"})
    assert r.status_code == 404


def test_assign_edition_to_release(client, session, sample_game):
    from arcadarr.models import Edition, VerificationStatus

    gid = sample_game.id
    rel_id = client.post(
        f"/api/games/{gid}/releases", json={"name": "Rev A"}
    ).json()["id"]

    e = Edition(
        game_id=gid,
        file_path="/tmp/fake.sfc",
        file_size=1024,
        region="USA",
        verification_status=VerificationStatus.UNVERIFIED,
        quality_score=50,
    )
    session.add(e); session.commit(); session.refresh(e)

    r = client.post(
        f"/api/editions/{e.id}/assign-release",
        json={"release_id": rel_id},
    )
    assert r.status_code == 200, r.text
    assert r.json()["release_id"] == rel_id

    listed = client.get(f"/api/games/{gid}/releases").json()
    assert listed[0]["edition_count"] == 1

    # Detach
    r = client.post(
        f"/api/editions/{e.id}/assign-release",
        json={"release_id": None},
    )
    assert r.json()["release_id"] is None


def test_assign_release_rejects_cross_game(client, session, sample_platform):
    from arcadarr.models import Edition, Game, VerificationStatus

    g1 = Game(title="A", slug="a", platform_id=sample_platform.id)
    g2 = Game(title="B", slug="b", platform_id=sample_platform.id)
    session.add_all([g1, g2]); session.commit()

    rel_id = client.post(
        f"/api/games/{g1.id}/releases", json={"name": "x"}
    ).json()["id"]

    e = Edition(
        game_id=g2.id, file_path="/tmp/x.sfc", file_size=1,
        region="USA", verification_status=VerificationStatus.UNVERIFIED,
        quality_score=10,
    )
    session.add(e); session.commit(); session.refresh(e)

    r = client.post(
        f"/api/editions/{e.id}/assign-release",
        json={"release_id": rel_id},
    )
    assert r.status_code == 400


def test_release_delete_detaches_editions_does_not_delete_them(
    client, session, sample_game,
):
    from arcadarr.models import Edition, VerificationStatus

    gid = sample_game.id
    rel_id = client.post(
        f"/api/games/{gid}/releases", json={"name": "Rev A"}
    ).json()["id"]

    e = Edition(
        game_id=gid, file_path="/tmp/keep.sfc", file_size=1,
        region="USA", verification_status=VerificationStatus.UNVERIFIED,
        quality_score=50, release_id=rel_id,
    )
    session.add(e); session.commit(); eid = e.id

    assert client.delete(f"/api/releases/{rel_id}").status_code == 204
    session.expire_all()
    survivor = session.get(Edition, eid)
    assert survivor is not None
    assert survivor.release_id is None


# ---------- Companion files ----------


def test_companion_upload_list_download_delete(client, sample_game):
    gid = sample_game.id
    payload = b"SAVESTATE-DATA"

    r = client.post(
        f"/api/games/{gid}/companions?kind=savestate",
        files={"file": ("save.state", io.BytesIO(payload), "application/octet-stream")},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    cid = body["id"]
    assert body["kind"] == "savestate"
    assert body["file_size"] == len(payload)

    rows = client.get(f"/api/games/{gid}/companions").json()
    assert len(rows) == 1

    r = client.get(f"/api/companions/{cid}/download")
    assert r.status_code == 200
    assert r.content == payload

    assert client.delete(f"/api/companions/{cid}").status_code == 204
    assert client.get(f"/api/games/{gid}/companions").json() == []


def test_companion_rejects_empty_file(client, sample_game):
    gid = sample_game.id
    r = client.post(
        f"/api/games/{gid}/companions?kind=save",
        files={"file": ("empty.sav", io.BytesIO(b""), "application/octet-stream")},
    )
    assert r.status_code == 400


def test_companion_kind_validation(client, sample_game):
    r = client.post(
        f"/api/games/{sample_game.id}/companions?kind=garbage",
        files={"file": ("x.bin", io.BytesIO(b"abc"), "application/octet-stream")},
    )
    assert r.status_code == 422


def test_companion_404_when_game_missing(client):
    r = client.post(
        "/api/games/9999/companions?kind=save",
        files={"file": ("x.sav", io.BytesIO(b"a"), "application/octet-stream")},
    )
    assert r.status_code == 404


# ---------- Artwork ----------


def test_artwork_upload_list_serve_delete(client, sample_game):
    gid = sample_game.id
    # Minimal valid PNG header
    png = bytes.fromhex(
        "89504E470D0A1A0A0000000D49484452000000010000000108020000"
        "00907753DE0000000C49444154789C636060600000000400015D4F8E"
        "8B0000000049454E44AE426082"
    )
    r = client.post(
        f"/api/games/{gid}/artwork?kind=marquee",
        files={"file": ("logo.png", io.BytesIO(png), "image/png")},
    )
    assert r.status_code == 201, r.text
    aid = r.json()["id"]

    rows = client.get(f"/api/games/{gid}/artwork").json()
    assert len(rows) == 1

    r = client.get(f"/api/artwork/{aid}")
    assert r.status_code == 200
    assert r.content == png

    assert client.delete(f"/api/artwork/{aid}").status_code == 204
    assert client.get(f"/api/games/{gid}/artwork").json() == []


def test_artwork_rejects_non_image(client, sample_game):
    r = client.post(
        f"/api/games/{sample_game.id}/artwork?kind=marquee",
        files={"file": ("x.txt", io.BytesIO(b"hello"), "text/plain")},
    )
    assert r.status_code == 400


def test_artwork_kind_validation(client, sample_game):
    r = client.post(
        f"/api/games/{sample_game.id}/artwork?kind=invalid_kind",
        files={"file": ("x.png", io.BytesIO(b"abc"), "image/png")},
    )
    assert r.status_code == 422


def test_artwork_404_when_game_missing(client):
    png = bytes.fromhex("89504E470D0A1A0A")
    r = client.post(
        "/api/games/9999/artwork?kind=marquee",
        files={"file": ("x.png", io.BytesIO(png), "image/png")},
    )
    assert r.status_code == 404
