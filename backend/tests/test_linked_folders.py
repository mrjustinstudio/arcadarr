"""A system folder inside the library may be a link to another drive.
Imports, upgrades and removals work there; ".." is still refused
(test_path_safety)."""

from __future__ import annotations

import hashlib
import os
import zlib
from pathlib import Path

import pytest

from arcadarr import runtime_config, verification
from arcadarr.organize import recycle

from .test_import_pipeline_full import _drop_dat, _write

N64 = "Nintendo - Nintendo 64"


@pytest.fixture(autouse=True)
def reset_caches():
    verification.clear_cache()
    yield
    verification.clear_cache()


def _link_n64(isolated_data_dir) -> Path:
    """library/<N64 folder> -> second-drive/N64. Returns the real folder."""
    real = isolated_data_dir / "second-drive" / "N64"
    real.mkdir(parents=True)
    link = isolated_data_dir / "library" / N64
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(real, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this machine can't make links")
    return real


def test_an_import_into_a_linked_system_folder_works(client, isolated_data_dir):
    real = _link_n64(isolated_data_dir)
    rom = isolated_data_dir / "library" / "Mario.z64"
    _write(rom, b"\x11" * 512)
    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    body = client.post("/api/import/run", json={"file_paths": [str(rom)]}).json()
    assert len(body["imported"]) == 1
    [edition] = client.get(f"/api/games/{g['id']}").json()["editions"]
    assert Path(edition["file_path"]).exists()
    assert [p.name for p in real.iterdir()] == [Path(edition["file_path"]).name]


def test_an_upgrade_in_a_linked_system_folder_recycles_the_old_copy(client, isolated_data_dir):
    real = _link_n64(isolated_data_dir)
    root = isolated_data_dir / "recycle"
    runtime_config.set_value(recycle.SETTING_KEY, str(root))
    library = isolated_data_dir / "library"

    rom_a = library / "Mario.z64"
    _write(rom_a, b"\xff" * 1024)
    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    client.post("/api/import/run", json={"file_paths": [str(rom_a)]})
    old = Path(client.get(f"/api/games/{g['id']}").json()["editions"][0]["file_path"])
    assert old.exists()

    rom_b = library / "Mario (USA).z64"
    payload = b"\x42" * 2048
    _write(rom_b, payload)
    sha1 = hashlib.sha1(payload).hexdigest()
    crc = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
    _drop_dat(isolated_data_dir / "dats", sha1=sha1, crc=crc, title="Mario (USA)")
    client.post("/api/system/dats/refresh")
    assert len(client.post("/api/import/run", json={"file_paths": [str(rom_b)]}).json()["imported"]) == 1

    new = Path(client.get(f"/api/games/{g['id']}").json()["editions"][0]["file_path"])
    assert new.exists() and not old.exists()
    assert real.is_dir() and (library / N64).is_dir()
    moved = [p for p in root.rglob("*") if p.is_file() and p.name != recycle.LOG_NAME]
    assert [p.read_bytes() for p in moved] == [b"\xff" * 1024]


def test_removing_a_copy_in_a_linked_folder_leaves_the_folder(client, isolated_data_dir):
    real = _link_n64(isolated_data_dir)
    rom = isolated_data_dir / "library" / N64 / "Bad.z64"
    rom.write_bytes(b"bad")
    assert recycle.remove(rom, "bad copy") == "deleted"
    assert not (real / "Bad.z64").exists()
    assert real.is_dir() and (isolated_data_dir / "library" / N64).is_dir()


def test_the_bin_keeps_a_linked_folders_place(client, isolated_data_dir):
    _link_n64(isolated_data_dir)
    root = isolated_data_dir / "recycle"
    runtime_config.set_value(recycle.SETTING_KEY, str(root))
    rom = isolated_data_dir / "library" / N64 / "Old.z64"
    rom.write_bytes(b"old")
    assert recycle.recycle(rom, "replaced") == "recycled"
    [moved] = [p for p in root.rglob("*.z64")]
    assert moved.parent.name == N64
