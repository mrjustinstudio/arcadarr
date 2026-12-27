"""Encrypted backups + webhook + audit max-size guard.

Backups are SQLite-only — the live engine's online ``.backup()`` call
underpins them. Postgres deployments are expected to use ``pg_dump``
out-of-band, so the whole module is gated on SQLite.
"""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from arcadarr import runtime_config
from arcadarr.services import backup, library_audit

pytestmark = pytest.mark.requires_sqlite


def test_unencrypted_backup_round_trips(client, isolated_data_dir):
    summary = backup.run_backup()
    assert summary["encrypted"] is False
    path = Path(summary["path"])
    assert path.suffix == ".gz"  # arcadarr-stamp.db.gz
    assert path.exists()
    raw = gzip.decompress(path.read_bytes())
    # SQLite headers begin with this magic string.
    assert raw.startswith(b"SQLite format 3")


def test_encrypted_backup_round_trips(client, isolated_data_dir):
    runtime_config.set_value("security.backup_passphrase", "correct horse battery")
    summary = backup.run_backup()
    assert summary["encrypted"] is True
    path = Path(summary["path"])
    assert path.name.endswith(".db.gz.enc")
    blob = path.read_bytes()
    decrypted = backup.decrypt_blob(blob, "correct horse battery")
    raw = gzip.decompress(decrypted)
    assert raw.startswith(b"SQLite format 3")


def test_decrypt_with_wrong_passphrase_fails(client, isolated_data_dir):
    runtime_config.set_value("security.backup_passphrase", "right")
    summary = backup.run_backup()
    blob = Path(summary["path"]).read_bytes()
    with pytest.raises(Exception):
        backup.decrypt_blob(blob, "wrong")


def test_webhook_invoked_when_configured(client, isolated_data_dir, monkeypatch):
    runtime_config.set_value("security.backup_webhook_url", "http://hook.test/upload")

    posted = {}

    class FakeRes:
        def raise_for_status(self):
            pass

    class FakeClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, files=None, headers=None):
            posted["url"] = url
            posted["filename"] = files["backup"][0]
            posted["headers"] = headers
            return FakeRes()

    import httpx
    monkeypatch.setattr(httpx, "Client", FakeClient)

    summary = backup.run_backup()
    assert summary["webhook_ok"] is True
    assert posted["url"] == "http://hook.test/upload"
    assert posted["filename"].endswith((".db.gz", ".db.gz.enc"))


def test_webhook_skipped_when_unconfigured(client, isolated_data_dir):
    summary = backup.run_backup()
    assert summary["webhook_ok"] is False


def test_webhook_failure_does_not_break_backup(client, isolated_data_dir, monkeypatch):
    runtime_config.set_value("security.backup_webhook_url", "http://nope.test/")

    class BoomClient:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, *a, **kw):
            import httpx
            raise httpx.HTTPError("nope")

    import httpx
    monkeypatch.setattr(httpx, "Client", BoomClient)

    summary = backup.run_backup()
    # File still on disk even though webhook failed.
    assert Path(summary["path"]).exists()
    assert summary["webhook_ok"] is False


# ---------- audit max-size guard ----------


def test_audit_skips_huge_unverified_files(client, isolated_data_dir, monkeypatch):
    """The skip path only triggers when we'd actually have something to
    re-verify against. Load a sample dat so ``indexes`` is non-empty,
    then make our limit absurdly small so the test rom counts as
    'huge'."""
    from textwrap import dedent
    from arcadarr import verification

    dats_dir = isolated_data_dir / "dats"
    dats_dir.mkdir(exist_ok=True)
    (dats_dir / "x.dat").write_text(dedent("""\
        <?xml version="1.0"?>
        <datafile>
          <header><name>X</name><homepage>https://no-intro.org</homepage></header>
          <game name="X"><rom name="x" size="0" crc="00000000" sha1="0000000000000000000000000000000000000000"/></game>
        </datafile>
        """))
    verification.load_all_dats(dats_dir)

    g = client.post("/api/games", json={"title": "Huge", "platform_slug": "ps2"}).json()
    library = isolated_data_dir / "library"
    rom = library / "huge.iso"
    library.mkdir(parents=True, exist_ok=True)
    rom.write_bytes(b"\x00" * 1024)

    from arcadarr.db import SessionLocal
    from arcadarr.models import Edition

    with SessionLocal() as s:
        s.add(Edition(
            game_id=g["id"], file_path=str(rom),
            file_size=1024, region="USA",
        ))
        s.commit()

    summary = library_audit.run_library_audit(reverify_max_bytes=10)
    assert summary["skipped_reverify_too_large"] >= 1


# ---------- arcadarr decrypt-backup ----------


def test_cli_decrypt_backup_round_trip(tmp_path, monkeypatch):
    from arcadarr import cli
    from arcadarr.services import backup

    enc = tmp_path / "b.db.gz.enc"
    enc.write_bytes(backup._encrypt_blob(b"plain bytes", "s3cret pass"))
    out = tmp_path / "b.db.gz"
    monkeypatch.setenv("ARCADARR_BACKUP_PASSPHRASE", "s3cret pass")
    assert cli.dispatch(["decrypt-backup", str(enc), "-o", str(out)]) == 0
    assert out.read_bytes() == b"plain bytes"


def test_cli_decrypt_backup_wrong_passphrase(tmp_path, monkeypatch):
    from arcadarr import cli
    from arcadarr.services import backup

    enc = tmp_path / "b.db.gz.enc"
    enc.write_bytes(backup._encrypt_blob(b"plain bytes", "right"))
    monkeypatch.setenv("ARCADARR_BACKUP_PASSPHRASE", "wrong")
    assert cli.dispatch(["decrypt-backup", str(enc), "-o", str(tmp_path / "x")]) == 1
    assert not (tmp_path / "x").exists()
