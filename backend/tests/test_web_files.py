"""The web pages and their scripts go out compressed for a browser that asks;
API answers never do. The fingerprinted scripts and styles are kept a year.
pip leaves the image once Arcadarr is installed. From The Vault."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "export const words = '" + "arcadarr " * 2000 + "';\n"


@pytest.fixture
def site(tmp_path, monkeypatch):
    from arcadarr import main

    root = tmp_path / "static"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>Arcadarr</title>" + " " * 2000, encoding="utf-8")
    (root / "assets" / "index-AbC123.js").write_bytes(SCRIPT.encode())
    monkeypatch.setattr(main, "STATIC_DIR", root)
    from arcadarr.main import create_app

    with TestClient(create_app()) as c:
        yield c


def test_the_web_files_go_out_compressed_and_the_scripts_are_kept_a_year(site):
    asked = {"Accept-Encoding": "gzip"}
    js = site.get("/assets/index-AbC123.js", headers=asked)
    assert js.status_code == 200 and js.headers["content-encoding"] == "gzip"
    assert js.text == SCRIPT  # the client unpacks it
    assert js.headers["cache-control"] == "public, max-age=31536000, immutable"
    page = site.get("/games", headers=asked)
    assert page.status_code == 200 and page.headers.get("content-encoding") == "gzip"
    assert "immutable" not in page.headers.get("cache-control", "")
    # Nobody asked: nothing is compressed.
    plain = site.get("/assets/index-AbC123.js", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers


def test_api_answers_and_the_event_socket_are_never_compressed():
    from arcadarr.middleware import WebFilesGZip

    big = b'{"words": "' + b"x" * 5000 + b'"}'

    async def inner(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": big})

    async def call(path, root_path=""):
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        scope = {
            "type": "http",
            "path": root_path + path,
            "root_path": root_path,
            "headers": [(b"accept-encoding", b"gzip")],
            "method": "GET",
        }
        await WebFilesGZip(inner)(scope, receive, send)
        return dict(sent[0]["headers"])

    assert b"content-encoding" not in asyncio.run(call("/api/games"))
    assert b"content-encoding" not in asyncio.run(call("/ws/events"))
    # Under a URL base too.
    assert b"content-encoding" not in asyncio.run(call("/api/games", root_path="/arcadarr"))
    assert asyncio.run(call("/openapi.json")).get(b"content-encoding") == b"gzip"


def test_a_real_api_answer_is_not_compressed(client):
    r = client.get("/api/platforms", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and "content-encoding" not in r.headers


def test_pip_leaves_the_image_after_installing_arcadarr():
    docker = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    run = docker.split('pip install --no-cache-dir -e "/app/backend[postgres]"', 1)[1].split("\n\n", 1)[0]
    assert "python -m pip uninstall --yes pip" in run
    assert "ensurepip/_bundled" in run and '! python -c "import pip"' in run
    assert "--upgrade pip" not in docker
