"""End-to-end: dats loaded → import pipeline → editions get verified."""

from __future__ import annotations

import hashlib
import zlib
from textwrap import dedent

import pytest

from arcadarr import verification


def _write(p, payload: bytes):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(payload)
    return (
        hashlib.sha1(payload).hexdigest(),
        f"{zlib.crc32(payload) & 0xFFFFFFFF:08x}",
    )


def _drop_dat(dats_dir, *, sha1, crc, title="Super Mario 64 (USA)", source="nointro", bad=False):
    homepage = "https://www.no-intro.org" if source == "nointro" else "http://redump.org"
    name = f"{title} [b]" if bad else title
    dats_dir.mkdir(parents=True, exist_ok=True)
    f = dats_dir / f"{source}.dat"
    f.write_text(dedent(f"""\
        <?xml version="1.0"?>
        <datafile>
          <header><name>Test</name><homepage>{homepage}</homepage></header>
          <game name="{name}">
            <rom name="rom.bin" size="0" crc="{crc}" sha1="{sha1}"/>
          </game>
        </datafile>
        """))


@pytest.fixture(autouse=True)
def reload_dats(isolated_data_dir):
    """Reload the verification cache from the per-test dats dir on each test."""
    verification.clear_cache()
    yield
    verification.clear_cache()


def test_lifespan_loads_dats(client, isolated_data_dir):
    sha1, crc = "a" * 40, "00000001"
    _drop_dat(isolated_data_dir / "dats", sha1=sha1, crc=crc)
    # Lifespan ran when client was instantiated — but since the dats dir was
    # empty at the time, we need refresh.
    res = client.post("/api/system/dats/refresh").json()
    assert len(res) == 1
    assert res[0]["source"] == "nointro"


def test_list_dats_endpoint(client, isolated_data_dir):
    _drop_dat(isolated_data_dir / "dats", sha1="b" * 40, crc="00000002")
    client.post("/api/system/dats/refresh")
    res = client.get("/api/system/dats").json()
    assert len(res) == 1
    assert res[0]["entry_count"] >= 1


def test_import_marks_edition_verified_nointro(client, isolated_data_dir):
    library = isolated_data_dir / "library"
    rom = library / "Super Mario 64 (USA).z64"
    sha1, crc = _write(rom, b"\xc0" * 1024)
    _drop_dat(isolated_data_dir / "dats", sha1=sha1, crc=crc)
    client.post("/api/system/dats/refresh")

    g = client.post(
        "/api/games", json={"title": "Super Mario 64", "platform_slug": "n64"}
    ).json()

    res = client.post("/api/import/run", json={"file_paths": [str(rom)]}).json()
    assert len(res["imported"]) == 1

    detail = client.get(f"/api/games/{g['id']}").json()
    edition = detail["editions"][0]
    assert edition["verification_status"] == "verified_nointro"
    assert edition["verification_hash"] == sha1


def test_import_marks_edition_unverified_when_no_match(client, isolated_data_dir):
    library = isolated_data_dir / "library"
    rom = library / "Super Mario 64 (USA).z64"
    _write(rom, b"\xff" * 512)
    _drop_dat(isolated_data_dir / "dats", sha1="0" * 40, crc="00000000")
    client.post("/api/system/dats/refresh")

    g = client.post(
        "/api/games", json={"title": "Super Mario 64", "platform_slug": "n64"}
    ).json()
    client.post("/api/import/run", json={"file_paths": [str(rom)]})
    detail = client.get(f"/api/games/{g['id']}").json()
    assert detail["editions"][0]["verification_status"] == "unverified"


def test_import_flags_bad_dump(client, isolated_data_dir):
    library = isolated_data_dir / "library"
    rom = library / "Super Mario 64 (USA).z64"
    sha1, crc = _write(rom, b"\xab" * 256)
    _drop_dat(isolated_data_dir / "dats", sha1=sha1, crc=crc, bad=True)
    client.post("/api/system/dats/refresh")

    g = client.post(
        "/api/games", json={"title": "Super Mario 64", "platform_slug": "n64"}
    ).json()
    client.post("/api/import/run", json={"file_paths": [str(rom)]})
    detail = client.get(f"/api/games/{g['id']}").json()
    assert detail["editions"][0]["verification_status"] == "bad_dump"


def test_import_redump_marks_verified_redump(client, isolated_data_dir):
    library = isolated_data_dir / "library"
    rom = library / "Final Fantasy VII (USA).chd"
    sha1, crc = _write(rom, b"\xee" * 1024)
    _drop_dat(
        isolated_data_dir / "dats",
        sha1=sha1, crc=crc,
        title="Final Fantasy VII (USA)", source="redump",
    )
    client.post("/api/system/dats/refresh")

    g = client.post(
        "/api/games",
        json={"title": "Final Fantasy VII", "platform_slug": "ps1"},
    ).json()
    client.post("/api/import/run", json={"file_paths": [str(rom)]})
    detail = client.get(f"/api/games/{g['id']}").json()
    assert detail["editions"][0]["verification_status"] == "verified_redump"


def test_metrics_reflects_verified_pct_after_import(client, isolated_data_dir):
    library = isolated_data_dir / "library"
    rom = library / "Game (USA).nes"
    sha1, crc = _write(rom, b"\xab" * 64)
    _drop_dat(isolated_data_dir / "dats", sha1=sha1, crc=crc, title="Game (USA)")
    client.post("/api/system/dats/refresh")

    g = client.post("/api/games", json={"title": "Game", "platform_slug": "nes"}).json()
    client.post("/api/import/run", json={"file_paths": [str(rom)]})

    body = client.get("/metrics").text
    # Single edition, verified → 1.0
    assert "arcadarr_verified_pct 1.0" in body
    assert 'arcadarr_editions_total{verification_status="verified_nointro"} 1' in body
    assert g["id"]
