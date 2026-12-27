"""Recycle bin for ROMs an upgrade replaces."""

from __future__ import annotations

import csv
import hashlib
import zlib
from pathlib import Path

import pytest

from arcadarr import runtime_config, verification
from arcadarr.organize import recycle

from .test_import_pipeline_full import _drop_dat, _write


@pytest.fixture(autouse=True)
def reset_caches():
    verification.clear_cache()
    yield
    verification.clear_cache()


def _bin(isolated_data_dir) -> Path:
    root = isolated_data_dir / "recycle"
    runtime_config.set_value(recycle.SETTING_KEY, str(root))
    return root


def _recycled(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file() and p.name != recycle.LOG_NAME)


def test_without_a_recycle_bin_the_file_stays(client, isolated_data_dir):
    rom = isolated_data_dir / "library" / "Mario.z64"
    _write(rom, b"x")
    assert recycle.recycle(rom, "test") == "kept"
    assert rom.exists()


def test_missing_file(client, isolated_data_dir):
    _bin(isolated_data_dir)
    assert recycle.recycle(isolated_data_dir / "library" / "nope.z64", "test") == "missing"


def test_recycled_under_dated_folder_keeping_library_path_and_logged(client, isolated_data_dir):
    root = _bin(isolated_data_dir)
    rom = isolated_data_dir / "library" / "n64" / "Mario.z64"
    _write(rom, b"x" * 10)
    assert recycle.recycle(rom, "replaced by an upgrade") == "recycled"
    assert not rom.exists()
    [moved] = _recycled(root)
    assert moved.parent.parent.name.startswith("Arcadarr ")
    assert moved.relative_to(moved.parent.parent).as_posix() == "n64/Mario.z64"
    rows = list(csv.reader((root / recycle.LOG_NAME).open(encoding="utf-8")))
    assert rows[0] == recycle.LOG_HEADER
    assert rows[1][1] == "moved" and rows[1][5] == "1"
    assert "replaced by an upgrade" in rows[1][6]


def test_name_clash_gets_a_number(client, isolated_data_dir):
    root = _bin(isolated_data_dir)
    for _ in range(2):
        rom = isolated_data_dir / "library" / "Mario.z64"
        _write(rom, b"x")
        recycle.recycle(rom, "test")
    assert [p.name for p in _recycled(root)] == ["Mario (2).z64", "Mario.z64"]


def test_cue_sheet_takes_its_tracks_but_never_the_kept_file(client, isolated_data_dir):
    root = _bin(isolated_data_dir)
    folder = isolated_data_dir / "library" / "psx"
    cue = folder / "Game.cue"
    _write(folder / "Game (Track 1).bin", b"1")
    _write(folder / "Game (Track 2).bin", b"2")
    _write(folder / "Other.bin", b"o")
    _write(
        cue,
        b'FILE "Game (Track 1).bin" BINARY\n  TRACK 01 MODE2/2352\n'
        b'FILE "Game (Track 2).bin" BINARY\n',
    )
    assert recycle.recycle(cue, "test", keep={folder / "Game (Track 2).bin"}) == "recycled"
    assert sorted(p.name for p in _recycled(root)) == ["Game (Track 1).bin", "Game.cue"]
    assert (folder / "Game (Track 2).bin").exists()
    assert (folder / "Other.bin").exists()


def test_m3u_and_gdi_members(client, isolated_data_dir):
    folder = isolated_data_dir / "library" / "dc"
    _write(folder / "a.chd", b"a")
    _write(folder / "b.chd", b"b")
    m3u = folder / "Game.m3u"
    _write(m3u, b"#EXTM3U\na.chd\nsub/b.chd\n")
    assert [p.name for p in recycle.sheet_members(m3u)] == ["a.chd", "b.chd"]
    gdi = folder / "Game.gdi"
    _write(folder / "track01.bin", b"1")
    _write(folder / "track 02.raw", b"2")
    _write(gdi, b'2\n1 0 4 2352 track01.bin 0\n2 600 0 2352 "track 02.raw" 0\n')
    assert [p.name for p in recycle.sheet_members(gdi)] == ["track01.bin", "track 02.raw"]


def test_upgrade_moves_the_replaced_rom_to_the_recycle_bin(client, isolated_data_dir):
    root = _bin(isolated_data_dir)
    library = isolated_data_dir / "library"

    rom_a = library / "Mario.z64"
    _write(rom_a, b"\xff" * 1024)
    g = client.post("/api/games", json={"title": "Mario", "platform_slug": "n64"}).json()
    client.post("/api/import/run", json={"file_paths": [str(rom_a)]})
    old_path = Path(client.get(f"/api/games/{g['id']}").json()["editions"][0]["file_path"])
    assert old_path.exists()

    rom_b = library / "Mario (USA).z64"
    payload = b"\x42" * 2048
    _write(rom_b, payload)
    sha1 = hashlib.sha1(payload).hexdigest()
    crc = f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}"
    _drop_dat(isolated_data_dir / "dats", sha1=sha1, crc=crc, title="Mario (USA)")
    client.post("/api/system/dats/refresh")
    assert len(client.post("/api/import/run", json={"file_paths": [str(rom_b)]}).json()["imported"]) == 1

    new_path = Path(client.get(f"/api/games/{g['id']}").json()["editions"][0]["file_path"])
    assert new_path.exists()
    assert not old_path.exists()
    [moved] = _recycled(root)
    assert moved.read_bytes() == b"\xff" * 1024


def test_setting_is_writable(client):
    assert client.put("/api/settings", json={"values": {recycle.SETTING_KEY: "/r"}}).status_code == 200
    assert recycle.bin_path() == Path("/r")
