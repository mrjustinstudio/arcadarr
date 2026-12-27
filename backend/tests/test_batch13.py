"""Backup, library audit, digest, upgrade-path eligibility, dat upload."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest


# ---------- backup ----------
#
# Backups use sqlite3.Connection.backup; deployments on Postgres /
# external engines use pg_dump out-of-band, so these tests skip on
# non-SQLite engines.


@pytest.mark.requires_sqlite
def test_backup_writes_file(client, isolated_data_dir):
    from arcadarr.services import backup

    summary = backup.run_backup()
    assert summary["path"] is not None
    assert Path(summary["path"]).exists()
    assert summary["size_bytes"] > 0


@pytest.mark.requires_sqlite
def test_backup_rotates_to_keep(client, isolated_data_dir):
    from arcadarr.services import backup

    # Run backup more than KEEP times — older ones should be gone.
    for _ in range(backup.KEEP + 3):
        backup.run_backup()
    files = list(isolated_data_dir.joinpath("backups").glob("arcadarr-*.db"))
    assert len(files) <= backup.KEEP


@pytest.mark.requires_sqlite
def test_backup_lists_via_helper(client, isolated_data_dir):
    from arcadarr.services import backup

    backup.run_backup()
    rows = backup.list_backups()
    assert rows
    assert rows[0]["name"].startswith("arcadarr-")


# ---------- library audit ----------


def test_audit_flags_missing_file(client, isolated_data_dir):
    g = client.post("/api/games", json={"title": "X", "platform_slug": "n64"}).json()
    from arcadarr.db import SessionLocal
    from arcadarr.models import Edition
    from arcadarr.services import library_audit

    with SessionLocal() as s:
        s.add(Edition(game_id=g["id"], file_path="/nonexistent/x.z64", region="USA"))
        s.commit()

    summary = library_audit.run_library_audit()
    assert summary["missing"] == 1


def test_audit_flags_size_mismatch(client, isolated_data_dir):
    g = client.post("/api/games", json={"title": "X", "platform_slug": "n64"}).json()
    rom = isolated_data_dir / "library" / "x.z64"
    rom.write_bytes(b"a" * 100)
    from arcadarr.db import SessionLocal
    from arcadarr.models import Edition
    from arcadarr.services import library_audit

    with SessionLocal() as s:
        s.add(Edition(
            game_id=g["id"],
            file_path=str(rom),
            file_size=999,    # actual is 100
            region="USA",
        ))
        s.commit()

    summary = library_audit.run_library_audit()
    assert summary["size_mismatch"] == 1


def test_audit_endpoint_lists_issues(client, isolated_data_dir):
    g = client.post("/api/games", json={"title": "X", "platform_slug": "n64"}).json()
    from arcadarr.db import SessionLocal
    from arcadarr.models import Edition
    from arcadarr.services import library_audit

    with SessionLocal() as s:
        s.add(Edition(game_id=g["id"], file_path="/missing", region="USA"))
        s.commit()
    library_audit.run_library_audit()

    res = client.get("/api/system/audit/issues").json()
    assert any(i["kind"] == "missing" for i in res["issues"])


# ---------- digest ----------


def test_digest_records_and_flushes(client):
    from arcadarr.services import digest

    digest.clear()
    digest.record_grab_failed(title="A", reason="x")
    digest.record_grab_failed(title="B", reason="y")
    assert digest.buffered_count() == 2

    summary = digest.flush()
    assert summary["count"] == 2
    assert "A" in summary["sample"]
    assert digest.buffered_count() == 0


def test_digest_flush_empty_no_op(client):
    from arcadarr.services import digest

    digest.clear()
    summary = digest.flush()
    assert summary["count"] == 0


# ---------- upgrade-path eligibility ----------


def test_grab_sweep_picks_up_below_cutoff_edition(client, isolated_data_dir):
    """A monitored game whose edition's quality_score is below the
    profile cutoff should re-enter the eligible pool."""
    from arcadarr.db import SessionLocal
    from arcadarr.models import Edition, QualityProfile
    from arcadarr.services.grab_sweep import _eligible_games

    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    with SessionLocal() as s:
        # Default profile already has cutoff=0; bump it so the existing
        # edition's low score makes it eligible.
        prof = s.scalars(s.query(QualityProfile).statement).first()
        # Re-fetch via select to avoid TypeError on s.scalars(query.statement)
    from sqlalchemy import select
    with SessionLocal() as s:
        prof = s.scalar(select(QualityProfile).where(QualityProfile.is_default.is_(True)))
        prof.cutoff = 80
        s.add(Edition(
            game_id=g["id"], file_path="/x.z64", region="USA", quality_score=10,
        ))
        s.commit()
        rows = _eligible_games(s, cap=5)
        ids = {r.id for r in rows}
        assert g["id"] in ids


def test_grab_sweep_skips_above_cutoff(client, isolated_data_dir):
    from arcadarr.db import SessionLocal
    from arcadarr.models import Edition, QualityProfile
    from arcadarr.services.grab_sweep import _eligible_games
    from sqlalchemy import select

    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    with SessionLocal() as s:
        prof = s.scalar(select(QualityProfile).where(QualityProfile.is_default.is_(True)))
        prof.cutoff = 50
        s.add(Edition(
            game_id=g["id"], file_path="/x.z64", region="USA", quality_score=200,
        ))
        s.commit()
        rows = _eligible_games(s, cap=5)
        ids = {r.id for r in rows}
        assert g["id"] not in ids


# ---------- WS subscriber metric ----------


def test_metrics_includes_ws_subscribers(client):
    body = client.get("/metrics").text
    assert "arcadarr_ws_subscribers" in body


# ---------- platform seed expanded ----------


def test_seeded_platforms_count_grew(client):
    rows = client.get("/api/platforms").json()
    slugs = {p["slug"] for p in rows}
    # Spot-check additions: NeoGeo, Saturn, GameCube, ColecoVision.
    for s in ("neogeo", "lynx", "gamecube", "coleco", "msx", "amiga", "3do"):
        assert s in slugs


# ---------- dat upload ----------


def test_dat_upload_writes_file_and_indexes(client, isolated_data_dir):
    body = dedent(f"""\
        <?xml version="1.0"?>
        <datafile>
          <header><name>Uploaded</name><homepage>https://no-intro.org</homepage></header>
          <game name="Test"><rom name="x" size="0" crc="00000001" sha1="{'a' * 40}"/></game>
        </datafile>
        """)
    res = client.post(
        "/api/system/dats/upload",
        files={"file": ("test.dat", body.encode(), "text/xml")},
    )
    assert res.status_code == 200
    rows = res.json()
    assert any(r["name"] == "Uploaded" for r in rows)
    assert (isolated_data_dir / "dats" / "test.dat").exists()


def test_dat_upload_rejects_wrong_extension(client):
    res = client.post(
        "/api/system/dats/upload",
        files={"file": ("notes.txt", b"hi", "text/plain")},
    )
    assert res.status_code == 400


def test_dat_upload_rejects_empty(client):
    res = client.post(
        "/api/system/dats/upload",
        files={"file": ("empty.dat", b"", "text/xml")},
    )
    assert res.status_code == 400
