"""GET /api/system/version — operator "what's running" probe."""

from __future__ import annotations


def test_version_endpoint_returns_expected_keys(client):
    r = client.get("/api/system/version")
    assert r.status_code == 200
    body = r.json()
    expected = {"version", "python_version", "platform", "hostname", "started_at"}
    assert expected <= set(body)


def test_version_string_is_present(client):
    body = client.get("/api/system/version").json()
    assert body["version"]
    import arcadarr

    # Written once, in arcadarr/__init__.py; never a placeholder.
    assert body["version"] == arcadarr.__version__
    assert body["version"] != "0.0.1"


def test_python_version_looks_like_a_version(client):
    body = client.get("/api/system/version").json()
    parts = body["python_version"].split(".")
    # Python {major.minor.micro} → 3 segments.
    assert len(parts) >= 2
    assert parts[0].isdigit()


def test_started_at_is_iso_8601(client):
    from datetime import datetime

    body = client.get("/api/system/version").json()
    # Should not raise.
    datetime.fromisoformat(body["started_at"])
