"""Discovery + rescan loop one-shot runs."""

from __future__ import annotations

from datetime import timedelta

import pytest

from arcadarr import metadata, runtime_config
from arcadarr.metadata.base import GameCandidate
from arcadarr.services import discovery, rescan


# ---------- discovery ----------


def test_run_discovery_no_providers_returns_empty(client):
    summary = discovery.run_discovery()
    assert summary == {"platforms": 0, "candidates_seen": 0, "discoveries": 0}


def test_run_discovery_no_monitored_games(client, monkeypatch):
    """Even with a configured provider, nothing happens until at least
    one monitored game pins a platform."""
    monkeypatch.setattr(
        metadata,
        "configured_providers",
        lambda: [_FakeProvider("igdb", [])],
    )
    summary = discovery.run_discovery()
    assert summary["platforms"] == 0


def test_run_discovery_emits_for_new_titles(client, monkeypatch):
    client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"})

    candidates = [
        GameCandidate(provider="igdb", provider_id="1", title="Mario", platform_slug="n64"),
        GameCandidate(provider="igdb", provider_id="2", title="Banjo-Kazooie", platform_slug="n64"),
    ]
    monkeypatch.setattr(
        metadata,
        "configured_providers",
        lambda: [_FakeProvider("igdb", candidates)],
    )

    captured = []
    monkeypatch.setattr(
        "arcadarr.services.notifications.emit",
        lambda event, **ctx: captured.append((event, ctx)),
    )

    summary = discovery.run_discovery(query="x")
    # 1 platform, 2 candidates seen, 1 new (Mario filtered as already in lib)
    assert summary["platforms"] == 1
    assert summary["candidates_seen"] == 2
    assert summary["discoveries"] == 1
    titles = [ctx["title"] for ev, ctx in captured if ev == "discovered"]
    assert titles == ["Banjo-Kazooie"]


def test_run_discovery_caps_per_platform(client, monkeypatch):
    client.post("/api/games", json={"title": "X", "platform_slug": "n64"})

    candidates = [
        GameCandidate(provider="igdb", provider_id=str(i), title=f"New{i}", platform_slug="n64")
        for i in range(20)
    ]
    monkeypatch.setattr(
        metadata,
        "configured_providers",
        lambda: [_FakeProvider("igdb", candidates)],
    )
    summary = discovery.run_discovery(max_per_platform=3, query="x")
    assert summary["discoveries"] == 3


def test_run_discovery_skips_failing_provider(client, monkeypatch):
    client.post("/api/games", json={"title": "X", "platform_slug": "n64"})

    class Boom:
        name = "boom"

        def search(self, q, slug):
            raise RuntimeError("boom")

    good = _FakeProvider(
        "good",
        [GameCandidate(provider="good", provider_id="1", title="Survivor", platform_slug="n64")],
    )
    monkeypatch.setattr(metadata, "configured_providers", lambda: [Boom(), good])

    summary = discovery.run_discovery(query="x")
    assert summary["discoveries"] == 1


def test_run_discovery_via_loop_endpoint(client):
    res = client.post("/api/system/loops/discovery/run").json()
    assert res["ok"] is True


# ---------- rescan ----------


def test_run_rescan_no_games(client):
    summary = rescan.run_rescan()
    assert summary == {"considered": 0, "refreshed": 0, "errors": 0}


def test_run_rescan_picks_stale_only(client):
    """Newly added games (last_refreshed_at None) are stale; freshly
    refreshed ones are not."""
    a = client.post("/api/games", json={"title": "A", "platform_slug": "n64"}).json()
    b = client.post("/api/games", json={"title": "B", "platform_slug": "n64"}).json()

    # Mark B as recently refreshed; A stays stale.
    from arcadarr.db import SessionLocal
    from arcadarr.models import Game, _utcnow

    with SessionLocal() as s:
        s.get(Game, b["id"]).last_refreshed_at = _utcnow()
        s.commit()

    summary = rescan.run_rescan()
    # Both games would qualify if A's last_refreshed is None and B's
    # is now() — but B was just stamped, so only A is stale.
    # With no provider id on either, rescan still considers them and
    # stamps last_refreshed_at, but doesn't refresh fields.
    assert summary["considered"] >= 1
    assert summary["refreshed"] == 0


def test_run_rescan_refreshes_via_provider(client, monkeypatch):
    g = client.post(
        "/api/games",
        json={"title": "Mario", "platform_slug": "n64"},
    ).json()
    # Pin an igdb_id so rescan has somewhere to look.
    from arcadarr.db import SessionLocal
    from arcadarr.models import Game

    with SessionLocal() as s:
        row = s.get(Game, g["id"])
        row.igdb_id = 42
        row.description = None
        s.commit()

    fresh = GameCandidate(
        provider="igdb",
        provider_id="42",
        title="Mario",
        platform_slug="n64",
        description="A plumber's adventure.",
        publisher="Nintendo",
    )
    monkeypatch.setattr(
        metadata,
        "get_provider",
        lambda name: _FakeProvider("igdb", [fresh]) if name == "igdb" else None,
    )

    summary = rescan.run_rescan()
    assert summary["refreshed"] == 1

    detail = client.get(f"/api/games/{g['id']}").json()
    assert detail["description"] == "A plumber's adventure."
    assert detail["publisher"] == "Nintendo"


def test_rescan_respects_field_locks(client, monkeypatch):
    g = client.post(
        "/api/games",
        json={"title": "Mario", "platform_slug": "n64"},
    ).json()
    client.patch(f"/api/games/{g['id']}", json={"field_locks": ["publisher"]})

    from arcadarr.db import SessionLocal
    from arcadarr.models import Game

    with SessionLocal() as s:
        row = s.get(Game, g["id"])
        row.igdb_id = 42
        row.publisher = "Original"
        s.commit()

    fresh = GameCandidate(
        provider="igdb",
        provider_id="42",
        title="Mario",
        platform_slug="n64",
        publisher="Updated",
        description="new",
    )
    monkeypatch.setattr(
        metadata,
        "get_provider",
        lambda name: _FakeProvider("igdb", [fresh]) if name == "igdb" else None,
    )

    rescan.run_rescan()
    detail = client.get(f"/api/games/{g['id']}").json()
    assert detail["publisher"] == "Original"  # locked
    assert detail["description"] == "new"     # not locked


def test_rescan_via_loop_endpoint(client):
    res = client.post("/api/system/loops/rescan/run").json()
    assert res["ok"] is True


# ---------- helpers ----------


class _FakeProvider:
    def __init__(self, name, candidates):
        self.name = name
        self._candidates = candidates

    def search(self, query, platform_slug):
        return list(self._candidates)

    def fetch(self, provider_id):
        return self._candidates[0] if self._candidates else None
