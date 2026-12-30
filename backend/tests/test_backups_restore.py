"""System > Backups: list, back up now, download, delete, restore (API and
``arcadarr restore``). Restore always takes a fresh backup first."""

from __future__ import annotations

import gzip
import sqlite3

import pytest

from arcadarr import __version__, runtime_config
from arcadarr.services import backup

pytestmark = pytest.mark.requires_sqlite


def _marker() -> str | None:
    return runtime_config.get_with_fallback("test.marker", None)


def test_list_shows_date_size_version_and_encryption(client, isolated_data_dir):
    made = client.post("/api/system/backups").json()["summary"]
    body = client.get("/api/system/backups").json()
    [row] = body["backups"]
    assert row["name"].endswith(f"-v{__version__}.db.gz")
    assert row["name"] == made["path"].replace("\\", "/").rsplit("/", 1)[-1]
    assert row["version"] == __version__
    assert row["encrypted"] is False
    assert row["size_bytes"] > 0 and row["created_at"].endswith("+00:00")
    assert body["keep"] == backup.KEEP


def test_old_names_without_a_version_still_list(client, isolated_data_dir):
    backup._backups_dir()
    (isolated_data_dir / "backups" / "arcadarr-20260101T000000Z.db.gz").write_bytes(b"x")
    [row] = client.get("/api/system/backups").json()["backups"]
    assert row["version"] is None and row["created_at"].startswith("2026-01-01")


def test_download_and_delete(client, isolated_data_dir):
    client.post("/api/system/backups")
    name = client.get("/api/system/backups").json()["backups"][0]["name"]
    res = client.get(f"/api/system/backups/{name}/download")
    assert res.status_code == 200
    assert gzip.decompress(res.content).startswith(b"SQLite format 3")
    assert client.delete(f"/api/system/backups/{name}").status_code == 200
    assert client.get("/api/system/backups").json()["backups"] == []


@pytest.mark.parametrize("name", ["arcadarr.db", "..%2Farcadarr.db", "arcadarr-x.db.gz"])
def test_names_outside_the_backups_folder_are_refused(client, isolated_data_dir, name):
    assert client.get(f"/api/system/backups/{name}/download").status_code == 404
    assert client.delete(f"/api/system/backups/{name}").status_code == 404


def test_restore_needs_confirm(client, isolated_data_dir):
    client.post("/api/system/backups")
    name = client.get("/api/system/backups").json()["backups"][0]["name"]
    res = client.post(f"/api/system/backups/{name}/restore", json={})
    assert res.status_code == 400
    assert "confirm" in res.json()["detail"]


def test_restore_a_listed_backup_takes_a_fresh_backup_first(client, isolated_data_dir):
    runtime_config.set_value("test.marker", "before")
    name = client.post("/api/system/backups").json()["backups"][0]["name"]
    runtime_config.set_value("test.marker", "after")

    res = client.post(f"/api/system/backups/{name}/restore", json={"confirm": True})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["restored"] is True
    assert _marker() == "before"
    # The database from just before the restore is kept, and holds "after".
    safety = backup.find(body["safety_backup"])
    assert safety is not None and safety.name != name
    raw = backup.decode(safety.read_bytes())
    tmp = isolated_data_dir / "check.db"
    tmp.write_bytes(raw)
    con = sqlite3.connect(tmp)
    assert con.execute("SELECT value FROM setting WHERE key='test.marker'").fetchone()[0] == "after"
    con.close()
    # The app keeps working on the restored database.
    assert client.get("/api/games").status_code == 200


def test_encrypted_restore_asks_for_the_passphrase(client, isolated_data_dir):
    runtime_config.set_value("security.backup_passphrase", "correct horse")
    runtime_config.set_value("test.marker", "before")
    row = client.post("/api/system/backups").json()["backups"][0]
    assert row["encrypted"] is True
    runtime_config.set_value("security.backup_passphrase", "")
    runtime_config.set_value("test.marker", "after")

    url = f"/api/system/backups/{row['name']}/restore"
    res = client.post(url, json={"confirm": True})
    assert res.status_code == 400 and "passphrase" in res.json()["detail"]
    res = client.post(url, json={"confirm": True, "passphrase": "wrong"})
    assert res.status_code == 400 and "Wrong passphrase" in res.json()["detail"]
    assert _marker() == "after"
    res = client.post(url, json={"confirm": True, "passphrase": "correct horse"})
    assert res.status_code == 200, res.text
    assert _marker() == "before"


def test_restore_from_an_uploaded_file(client, isolated_data_dir):
    runtime_config.set_value("test.marker", "uploaded")
    blob = gzip.decompress(
        backup.find(client.post("/api/system/backups").json()["backups"][0]["name"]).read_bytes()
    )
    runtime_config.set_value("test.marker", "after")
    # A bare .db works as well as a .db.gz.
    res = client.post(
        "/api/system/backups/restore-upload",
        files={"file": ("arcadarr.db", blob, "application/octet-stream")},
        data={"confirm": "true"},
    )
    assert res.status_code == 200, res.text
    assert _marker() == "uploaded"


def test_upload_restore_refuses_what_isnt_an_arcadarr_backup(client, isolated_data_dir):
    other = isolated_data_dir / "other.db"
    con = sqlite3.connect(other)
    con.execute("CREATE TABLE movies (id INTEGER)")
    con.commit()
    con.close()
    runtime_config.set_value("test.marker", "kept")
    for name, blob, words in [
        ("other.db", other.read_bytes(), "different app"),
        ("junk.db.gz", gzip.compress(b"not a database"), "isn't a database"),
        ("junk.bin", b"\x00\x01 random", "passphrase"),
    ]:
        res = client.post(
            "/api/system/backups/restore-upload",
            files={"file": (name, blob, "application/octet-stream")},
            data={"confirm": "true"},
        )
        assert res.status_code == 400, name
        assert words in res.json()["detail"], (name, res.json())
    assert _marker() == "kept"


def test_cli_restore(client, isolated_data_dir, capsys):
    from arcadarr import cli

    runtime_config.set_value("test.marker", "before")
    path = backup.find(client.post("/api/system/backups").json()["backups"][0]["name"])
    runtime_config.set_value("test.marker", "after")
    assert cli.dispatch(["restore", str(path), "--yes"]) == 0
    assert _marker() == "before"
    err = capsys.readouterr().err
    assert "keep backup files private" in err and "saved as arcadarr-" in err


def test_cli_restore_stops_without_yes(client, isolated_data_dir, monkeypatch):
    from arcadarr import cli

    path = backup.find(client.post("/api/system/backups").json()["backups"][0]["name"])
    monkeypatch.setattr("builtins.input", lambda *_: "no")
    assert cli.dispatch(["restore", str(path)]) == 1
