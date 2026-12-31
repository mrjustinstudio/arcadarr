"""A NUL in a typed path is a 400 in words, on every system. On Linux,
Path.resolve() raises ValueError for one, which was a 500 on
POST /api/import/scan (public test, Dec 30); Windows answers otherwise, so
the NUL is checked for itself, not left to the system."""

from __future__ import annotations

import pytest

NULS = ["\x00", "a\x00b", "/library/\x00"]


def test_typed_refuses_a_nul_and_keeps_the_rest():
    from arcadarr import typed_path

    for raw in NULS:
        with pytest.raises(typed_path.NotAPath):
            typed_path.typed(raw)
    assert typed_path.typed("  /mnt/roms  ").as_posix() == "/mnt/roms"


@pytest.mark.parametrize("raw", NULS)
def test_import_scan(client, raw):
    r = client.post("/api/import/scan", params={"path": raw})
    assert r.status_code == 400 and "NUL" in r.json()["detail"]


@pytest.mark.parametrize("raw", NULS)
def test_import_run_skips_it(client, raw):
    r = client.post("/api/import/run", json={"file_paths": [raw]})
    assert r.status_code == 200 and r.json()["skipped"] == [raw]


@pytest.mark.parametrize("raw", NULS)
def test_a_new_library_folder(client, raw):
    r = client.post("/api/library-folders", json={"name": "Two", "path": raw})
    assert r.status_code == 400 and "NUL" in r.json()["detail"]


@pytest.mark.parametrize("raw", NULS)
def test_the_wizards_library_folder(client, raw):
    r = client.post("/api/system/wizard/complete", json={"profile_id": "no-intro", "library_root": raw})
    assert r.status_code == 400 and "NUL" in r.json()["detail"]


@pytest.mark.parametrize("raw", NULS)
def test_moving_over_folders(client, raw):
    r = client.post("/api/moving-over/esde", data={"folder": raw})
    assert r.status_code == 400 and "NUL" in r.json()["detail"]
    r = client.post("/api/moving-over/esde", data={"folder": "/nowhere", "rom_dir": raw})
    assert r.status_code == 400 and "NUL" in r.json()["detail"]


@pytest.mark.requires_sqlite  # Postgres can't hold a NUL, so it can't be saved there
def test_a_saved_library_folder_with_a_nul_is_as_if_none(monkeypatch):
    from arcadarr import runtime_config
    from arcadarr.config import settings
    from arcadarr.services import library_dir

    monkeypatch.setattr(settings, "library_dir", None)
    monkeypatch.setattr(library_dir, "from_env", lambda: False)
    runtime_config.set_value(library_dir.LIBRARY_DIR_KEY, "/x\x00y")
    library_dir.apply_saved()
    assert settings.library_dir is None


def test_a_log_name_ending_in_a_newline_is_not_a_log_file(tmp_path, monkeypatch):
    from arcadarr.services import logbuffer

    (tmp_path / "arcadarr.log").write_text("x")
    monkeypatch.setattr(logbuffer, "_log_dir", tmp_path)
    assert logbuffer.file_path("arcadarr.log") == tmp_path / "arcadarr.log"
    assert logbuffer.file_path("arcadarr.log\n") is None
    assert logbuffer.file_path("arcadarr.log.1\n") is None
