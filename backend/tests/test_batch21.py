"""B21 — list import/export, audit auto-fix, RetroAchievements,
incoming webhooks."""

from __future__ import annotations

import csv
import io
import json

# ---------- Lists: export ----------


def test_export_json_round_trips_a_game(client, sample_game, sample_platform):
    r = client.get("/api/lists/export?fmt=json")
    assert r.status_code == 200
    body = json.loads(r.content)
    assert body["version"] == 1
    assert any(
        g["slug"] == sample_game.slug and g["platform_slug"] == sample_platform.slug for g in body["games"]
    )


def test_export_csv_has_expected_headers(client, sample_game):
    r = client.get("/api/lists/export?fmt=csv")
    assert r.status_code == 200
    text = r.content.decode()
    reader = csv.DictReader(io.StringIO(text))
    assert reader.fieldnames is not None
    assert "platform_slug" in reader.fieldnames
    assert "title" in reader.fieldnames


def test_export_monitored_only_filters(client, session, sample_platform):
    from arcadarr.models import Game

    g1 = Game(title="A", slug="a", platform_id=sample_platform.id, monitored=True)
    g2 = Game(title="B", slug="b", platform_id=sample_platform.id, monitored=False)
    session.add_all([g1, g2])
    session.commit()

    body = json.loads(client.get("/api/lists/export?monitored_only=true").content)
    slugs = {g["slug"] for g in body["games"]}
    assert "a" in slugs
    assert "b" not in slugs


# ---------- Lists: import ----------


def test_import_creates_new_game(client, sample_platform):
    payload = {
        "games": [
            {
                "platform_slug": sample_platform.slug,
                "title": "Final Fantasy VI",
                "monitored": True,
                "publisher": "Squaresoft",
            }
        ]
    }
    r = client.post("/api/lists/import", json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["created"] == 1
    assert body["unchanged"] == 0
    assert body["dry_run"] is False

    # Idempotent: re-running gives no new creates.
    r = client.post("/api/lists/import", json=payload)
    body = r.json()
    assert body["created"] == 0
    assert body["unchanged"] == 1


def test_import_skips_unknown_platform(client):
    r = client.post(
        "/api/lists/import",
        json={
            "games": [{"platform_slug": "nonexistent-zzz", "title": "X"}],
        },
    )
    body = r.json()
    assert body["skipped"] == 1
    assert "unknown platform" in body["skipped_reasons"][0]


def test_import_dry_run_does_not_persist(client, sample_platform):
    payload = {
        "games": [
            {"platform_slug": sample_platform.slug, "title": "Phantom"},
        ],
        "dry_run": True,
    }
    r = client.post("/api/lists/import", json=payload)
    assert r.json()["created"] == 1
    assert r.json()["dry_run"] is True

    # Real import would now create — confirms the dry run didn't.
    r = client.post("/api/lists/import", json={**payload, "dry_run": False})
    assert r.json()["created"] == 1


def test_import_update_existing_changes_publisher(client, sample_platform, session):
    from arcadarr.models import Game

    g = Game(
        title="Imported",
        slug="imported",
        platform_id=sample_platform.id,
        publisher="Original",
    )
    session.add(g)
    session.commit()

    r = client.post(
        "/api/lists/import",
        json={
            "games": [
                {
                    "platform_slug": sample_platform.slug,
                    "slug": "imported",
                    "title": "Imported",
                    "publisher": "Updated",
                }
            ],
            "update_existing": True,
        },
    )
    assert r.json()["updated"] == 1
    session.expire_all()
    assert session.get(Game, g.id).publisher == "Updated"


def test_import_csv(client, sample_platform):
    csv_text = (
        f"platform_slug,slug,title,monitored,publisher,developer\n"
        f"{sample_platform.slug},chrono,Chrono,true,Square,Square\n"
    )
    r = client.post(
        "/api/lists/import-csv",
        json={"csv_text": csv_text},
    )
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 1


def test_import_empty_request_400s(client):
    r = client.post("/api/lists/import", json={"games": []})
    assert r.status_code == 400


# ---------- Audit auto-fix ----------


def test_auto_fix_dry_run_reports_orphans_without_deleting(
    client,
    session,
    sample_game,
    isolated_data_dir,
):
    from arcadarr.models import Edition, VerificationStatus

    missing_path = isolated_data_dir / "ghost.sfc"  # never created
    e = Edition(
        game_id=sample_game.id,
        file_path=str(missing_path),
        file_size=10,
        region="USA",
        verification_status=VerificationStatus.UNVERIFIED,
        quality_score=10,
    )
    session.add(e)
    session.commit()

    # Run audit so it records an issue.
    client.post("/api/system/loops/library_audit/run")

    issues = client.get("/api/system/audit/issues").json()["issues"]
    assert any(i["kind"] == "missing" for i in issues)

    r = client.post("/api/system/audit/auto-fix?dry_run=true")
    body = r.json()
    assert body["deleted_orphans"] >= 1
    assert body["dry_run"] is True

    # Edition still in DB after dry run.
    session.expire_all()
    assert session.get(Edition, e.id) is not None


def test_auto_fix_apply_deletes_orphans(
    client,
    session,
    sample_game,
    isolated_data_dir,
):
    from arcadarr.models import Edition, VerificationStatus

    missing_path = isolated_data_dir / "ghost.sfc"
    e = Edition(
        game_id=sample_game.id,
        file_path=str(missing_path),
        file_size=10,
        region="USA",
        verification_status=VerificationStatus.UNVERIFIED,
        quality_score=10,
    )
    session.add(e)
    session.commit()
    eid = e.id

    client.post("/api/system/loops/library_audit/run")
    r = client.post("/api/system/audit/auto-fix?dry_run=false")
    assert r.json()["deleted_orphans"] >= 1
    session.expire_all()
    assert session.get(Edition, eid) is None


def test_auto_fix_size_mismatch_updates_recorded_size(
    client,
    session,
    sample_game,
    isolated_data_dir,
):
    from arcadarr.models import Edition, VerificationStatus

    rom = isolated_data_dir / "real.sfc"
    rom.write_bytes(b"X" * 200)

    e = Edition(
        game_id=sample_game.id,
        file_path=str(rom),
        file_size=999,  # wrong
        region="USA",
        verification_status=VerificationStatus.UNVERIFIED,
        quality_score=10,
    )
    session.add(e)
    session.commit()

    client.post("/api/system/loops/library_audit/run")
    r = client.post("/api/system/audit/auto-fix?dry_run=false")
    assert r.json()["fixed_size"] >= 1
    session.expire_all()
    assert session.get(Edition, e.id).file_size == 200


# ---------- RetroAchievements ----------


def test_ra_status_unconfigured(client):
    body = client.get("/api/retroachievements/status").json()
    assert body["configured"] is False


def test_ra_test_returns_unconfigured_message(client):
    body = client.post("/api/retroachievements/test").json()
    assert body["ok"] is False


def test_ra_game_endpoint_blocks_when_unconfigured(client):
    r = client.get("/api/retroachievements/games/1")
    assert r.status_code == 400


def test_ra_username_validate_with_creds(monkeypatch, client):
    from arcadarr import runtime_config

    real_get = runtime_config.get_with_fallback
    fake = {
        "retroachievements.username": "tester",
        "retroachievements.api_key": "abc",
    }

    # Only the RetroAchievements keys are faked; everything else (the
    # sign-in setting among them) reads as usual.
    def _get(key, default=None):
        return fake[key] if key in fake else real_get(key, default)

    monkeypatch.setattr(runtime_config, "get_with_fallback", _get)

    class FakeResp:
        status_code = 200

        def json(self):
            return {"User": "tester"}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, *a, **k):
            return FakeResp()

    from arcadarr.integrations import retroachievements as ra

    monkeypatch.setattr(ra.httpx, "Client", FakeClient)

    body = client.post("/api/retroachievements/test").json()
    assert body["ok"] is True
    assert body["username"] == "tester"


# ---------- Incoming webhooks ----------


def test_create_and_list_webhook(client):
    r = client.post("/api/webhooks", json={"name": "ci", "action": "noop"})
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "ci"
    assert body["action"] == "noop"
    assert body["token"]

    rows = client.get("/api/webhooks").json()
    assert len(rows) == 1


def test_create_webhook_rejects_invalid_action(client):
    r = client.post("/api/webhooks", json={"name": "x", "action": "format_my_drive"})
    assert r.status_code == 400


def test_create_webhook_rejects_duplicate_name(client):
    client.post("/api/webhooks", json={"name": "dup", "action": "noop"})
    r = client.post("/api/webhooks", json={"name": "dup", "action": "noop"})
    assert r.status_code == 409


def test_webhook_receiver_requires_token(client):
    created = client.post("/api/webhooks", json={"name": "rg", "action": "noop"}).json()

    # Wrong token.
    r = client.post(
        "/api/webhooks/incoming/rg",
        headers={"X-Webhook-Token": "wrong"},
    )
    assert r.status_code == 401

    # Right token, header form.
    r = client.post(
        "/api/webhooks/incoming/rg",
        headers={"X-Webhook-Token": created["token"]},
    )
    assert r.status_code == 200
    assert r.json()["action"] == "noop"


def test_webhook_receiver_query_token_works(client):
    created = client.post("/api/webhooks", json={"name": "qt", "action": "noop"}).json()
    r = client.post(f"/api/webhooks/incoming/qt?token={created['token']}")
    assert r.status_code == 200


def test_webhook_disabled_returns_403(client, session):
    from arcadarr.models import IncomingWebhook

    created = client.post("/api/webhooks", json={"name": "off", "action": "noop"}).json()
    row = session.get(IncomingWebhook, created["id"])
    row.enabled = False
    session.commit()

    r = client.post(
        "/api/webhooks/incoming/off",
        headers={"X-Webhook-Token": created["token"]},
    )
    assert r.status_code == 403


def test_webhook_monitor_igdb_action(client, session, sample_platform):
    from arcadarr.models import Game

    g = Game(
        title="Hooked",
        slug="hooked",
        platform_id=sample_platform.id,
        igdb_id=42,
        monitored=False,
    )
    session.add(g)
    session.commit()

    created = client.post(
        "/api/webhooks",
        json={"name": "mon", "action": "monitor_igdb"},
    ).json()
    r = client.post(
        "/api/webhooks/incoming/mon",
        headers={"X-Webhook-Token": created["token"]},
        json={"igdb_id": 42},
    )
    assert r.status_code == 200, r.text
    assert r.json()["result"]["ok"] is True
    session.expire_all()
    assert session.get(Game, g.id).monitored is True


def test_webhook_token_rotation_invalidates_old(client):
    created = client.post("/api/webhooks", json={"name": "rot", "action": "noop"}).json()
    rotated = client.post(f"/api/webhooks/{created['id']}/rotate-token").json()
    assert rotated["token"] != created["token"]

    # Old token now rejected.
    r = client.post(
        "/api/webhooks/incoming/rot",
        headers={"X-Webhook-Token": created["token"]},
    )
    assert r.status_code == 401


def test_webhook_run_grab_sweep_dispatches(client, monkeypatch):
    """The action should call run_grab_sweep — we patch that to a
    sentinel and observe."""
    sentinel = {"called": False}

    def fake_run_grab_sweep():
        sentinel["called"] = True
        return {"considered": 0, "grabbed": 0}

    from arcadarr.services import grab_sweep

    monkeypatch.setattr(grab_sweep, "run_grab_sweep", fake_run_grab_sweep)

    created = client.post(
        "/api/webhooks",
        json={"name": "gs", "action": "run_grab_sweep"},
    ).json()
    r = client.post(
        "/api/webhooks/incoming/gs",
        headers={"X-Webhook-Token": created["token"]},
    )
    assert r.status_code == 200, r.text
    assert sentinel["called"] is True
