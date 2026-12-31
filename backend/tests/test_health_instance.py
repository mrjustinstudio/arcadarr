"""GET /api/system/health says which running server answered, so a TV that
finds one server on two addresses lists it once."""

from __future__ import annotations

import re


def test_the_same_instance_on_every_call(client):
    first = client.get("/api/system/health").json()["instance"]
    assert re.fullmatch(r"[0-9a-f]{16}", first)
    assert client.get("/api/system/health").json()["instance"] == first


def test_it_is_there_signed_out(client, monkeypatch):
    from arcadarr import main, security

    monkeypatch.setattr(security, "is_auth_required", lambda: True)
    body = client.get("/api/system/health").json()
    assert body["instance"] == main.INSTANCE
    assert "checks" not in body  # signed out: the public part only


def test_it_is_kept_in_memory_only(client):
    from sqlalchemy import select

    from arcadarr import main
    from arcadarr.db import SessionLocal
    from arcadarr.models import Setting

    client.get("/api/system/health")
    with SessionLocal() as s:
        assert main.INSTANCE not in " ".join(str(v) for v in s.scalars(select(Setting.value)).all())
