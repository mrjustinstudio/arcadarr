"""The image's Docker HEALTHCHECK: unhealthy only when Arcadarr stops
answering or its own database fails, never for a library folder."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

DOCKERFILE = Path(__file__).resolve().parents[2] / "Dockerfile"


def _healthcheck() -> tuple[str, list[str]]:
    text = DOCKERFILE.read_text(encoding="utf-8").replace("\\\n", " ")
    m = re.search(r"^HEALTHCHECK (.*?) CMD (\[.*\])\s*$", text, re.M)
    assert m, "the Dockerfile has a HEALTHCHECK"
    return m.group(1), json.loads(m.group(2))


def test_the_timings_match_the_other_apps():
    opts, _ = _healthcheck()
    assert opts.split() == ["--interval=30s", "--timeout=5s", "--start-period=20s", "--retries=3"]


def test_the_open_health_answer_says_whether_the_database_works(client):
    assert client.get("/api/system/health").json()["database"] == "ok"


def test_a_failing_database_shows_but_an_offline_library_doesnt(client, monkeypatch, tmp_path):
    from arcadarr import runtime_config
    from arcadarr.config import settings

    monkeypatch.setattr(settings, "library_dir", tmp_path / "unplugged-drive")
    body = client.get("/api/system/health").json()
    assert body["database"] == "ok"

    def broken(*a, **k):
        raise OSError("disk I/O error")

    monkeypatch.setattr(runtime_config, "set_value", broken)
    r = client.get("/api/system/health")
    assert r.status_code == 200 and r.json()["database"] == "failing"


def test_the_bare_path_answers_with_a_url_base(isolated_data_dir, monkeypatch):
    from arcadarr import url_base
    from arcadarr.config import settings
    from arcadarr.main import create_app

    monkeypatch.setattr(settings, "url_base", "arcadarr/")
    try:
        with TestClient(create_app()) as c:
            assert c.get("/api/system/health").json()["database"] == "ok"
            assert c.get("/arcadarr/api/system/health").json()["database"] == "ok"
    finally:
        url_base.ACTIVE = ""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(answer: dict) -> tuple[HTTPServer, int]:
    class H(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = json.dumps(answer).encode() if self.path == "/api/system/health" else b"{}"
            self.send_response(200 if self.path == "/api/system/health" else 404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", _free_port()), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def _run_check(port: int) -> int:
    _, cmd = _healthcheck()
    assert cmd[:2] == ["python", "-c"]
    env = dict(os.environ, ARCADARR_PORT=str(port))
    return subprocess.run([sys.executable, "-c", cmd[2]], env=env, timeout=20, capture_output=True).returncode


@pytest.mark.parametrize(
    "answer,code",
    [
        ({"status": "ok", "database": "ok"}, 0),
        ({"status": "degraded", "database": "ok"}, 0),  # a library folder or the disk
        ({"status": "degraded", "database": "failing"}, 1),
    ],
)
def test_the_command_reads_the_database_field(answer, code):
    srv, port = _serve(answer)
    try:
        assert _run_check(port) == code
    finally:
        srv.shutdown()


def test_the_command_fails_when_nothing_answers():
    t = time.monotonic()
    assert _run_check(_free_port()) == 1
    assert time.monotonic() - t < 10
