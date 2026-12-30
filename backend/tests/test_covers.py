"""Cover-art download + cache + endpoints."""

from __future__ import annotations

import io

import pytest

from arcadarr.services import covers


PNG_HEADER = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def fake_image_response(monkeypatch):
    """Patch httpx.Client used by services.covers.download_cover so
    requests don't hit the network. Returns a small PNG payload."""

    class FakeStream:
        def __init__(self, payload, *, status=200, content_type="image/png"):
            self.status_code = status
            self.headers = {"content-type": content_type}
            self._payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def iter_bytes(self, chunk):
            yield self._payload

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def stream(self, method, url):
            return FakeStream(PNG_HEADER)

    import httpx

    monkeypatch.setattr(httpx, "Client", FakeClient)


# ---------- service helpers ----------


def test_download_cover_writes_file(fake_image_response):
    path = covers.download_cover(42, "https://example/cover.png")
    assert path is not None
    assert path.exists()
    assert path.suffix == ".png"
    assert covers.existing_cover(42) == path


def test_download_cover_replaces_old_extension(fake_image_response, isolated_data_dir):
    # Drop a stale .jpg first so we can confirm it's removed when a
    # .png comes in.
    old = covers.covers_dir() / "42.jpg"
    old.write_bytes(b"old")
    path = covers.download_cover(42, "https://example/cover.png")
    assert path.suffix == ".png"
    assert not old.exists()


def test_download_cover_invalid_url_returns_none(monkeypatch):
    import httpx

    class BoomClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def stream(self, method, url):
            raise httpx.HTTPError("nope")

    monkeypatch.setattr(httpx, "Client", BoomClient)
    assert covers.download_cover(1, "https://no") is None


def test_download_cover_skips_oversize(monkeypatch):
    """Files over MAX_BYTES are aborted and the partial removed."""
    big = b"\x00" * (covers.MAX_BYTES + 1)

    class FakeStream:
        status_code = 200
        headers = {"content-type": "image/png"}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def iter_bytes(self, chunk):
            # Yield in 2 chunks so we cross the size limit mid-stream.
            yield big[: len(big) // 2]
            yield big[len(big) // 2 :]

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def stream(self, method, url):
            return FakeStream()

    import httpx

    monkeypatch.setattr(httpx, "Client", FakeClient)
    assert covers.download_cover(7, "https://big") is None
    assert covers.existing_cover(7) is None


def test_save_uploaded_cover_validates_content_type():
    assert covers.save_uploaded_cover(1, b"x", "text/plain") is None
    assert covers.save_uploaded_cover(1, b"", "image/png") is None


def test_save_uploaded_cover_writes_png(isolated_data_dir):
    p = covers.save_uploaded_cover(99, PNG_HEADER, "image/png")
    assert p is not None
    assert p.suffix == ".png"


# ---------- endpoint integration ----------


def test_get_cover_redirects_to_remote_when_local_missing(client, fake_image_response):
    g = client.post(
        "/api/games",
        json={"title": "Mario", "platform_slug": "n64"},
    ).json()
    # The create's BackgroundTasks may run before our request finishes
    # (TestClient runs background sync after the response). Force a
    # "no cover_url" path by patching the row.
    from arcadarr.db import SessionLocal
    from arcadarr.models import Game

    with SessionLocal() as s:
        row = s.get(Game, g["id"])
        row.cover_url = "https://example/cover.png"
        s.commit()

    # Manually clear the cached cover so we exercise the redirect path.
    covers.remove_cover(g["id"])
    res = client.get(f"/api/games/{g['id']}/cover", follow_redirects=False)
    # Through Arcadarr's cover proxy, never straight to the other site
    # (img-src 'self').
    assert res.status_code == 302
    assert res.headers["location"] == "/api/covers?url=https%3A%2F%2Fexample%2Fcover.png"


def test_get_cover_404_when_no_cover_url(client):
    g = client.post(
        "/api/games",
        json={"title": "Mario", "platform_slug": "n64"},
    ).json()
    res = client.get(f"/api/games/{g['id']}/cover")
    assert res.status_code == 404


def test_post_cover_upload(client):
    g = client.post(
        "/api/games",
        json={"title": "Mario", "platform_slug": "n64"},
    ).json()
    res = client.post(
        f"/api/games/{g['id']}/cover",
        files={"file": ("a.png", PNG_HEADER, "image/png")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["cover_url"] == f"/api/games/{g['id']}/cover"


def test_post_cover_upload_rejects_non_image(client):
    g = client.post(
        "/api/games",
        json={"title": "Mario", "platform_slug": "n64"},
    ).json()
    res = client.post(
        f"/api/games/{g['id']}/cover",
        files={"file": ("a.txt", b"not an image", "text/plain")},
    )
    assert res.status_code == 400


def test_delete_game_removes_cached_cover(client, isolated_data_dir):
    g = client.post(
        "/api/games", json={"title": "Mario", "platform_slug": "n64"}
    ).json()
    covers.save_uploaded_cover(g["id"], PNG_HEADER, "image/png")
    assert covers.existing_cover(g["id"]) is not None

    client.delete(f"/api/games/{g['id']}")
    assert covers.existing_cover(g["id"]) is None


def test_create_game_kicks_off_cover_download(client, fake_image_response):
    """When a game is added with a cover_url, the BackgroundTasks
    handler runs the download to disk."""
    from arcadarr.metadata.base import GameCandidate

    class FakeProvider:
        name = "fake"

        @classmethod
        def from_config(cls):
            return cls()

        def fetch(self, _id):
            return GameCandidate(
                provider="fake",
                provider_id="1",
                title="Mario",
                platform_slug="n64",
                cover_url="https://example/cover.png",
            )

    # Patch the metadata.get_provider lookup so create_game uses our
    # fake without needing real credentials.
    from arcadarr import metadata

    orig = metadata.get_provider

    def patched(name):
        if name == "fake":
            return FakeProvider()
        return orig(name)

    metadata.get_provider = patched
    try:
        body = client.post(
            "/api/games",
            json={"provider": "fake", "provider_id": "1"},
        )
        assert body.status_code == 201
        gid = body.json()["id"]
        # Background task ran during the request — file should be on disk.
        assert covers.existing_cover(gid) is not None
    finally:
        metadata.get_provider = orig
