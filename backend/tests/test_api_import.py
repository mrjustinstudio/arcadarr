"""Manual import — scan + run."""

from __future__ import annotations

import pytest


@pytest.fixture
def library_root(isolated_data_dir):
    return isolated_data_dir / "library"


def _write_rom(path, size: int = 1024):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\x00" * size)


def test_scan_returns_candidates(client, library_root):
    _write_rom(library_root / "Super Mario 64 (USA).z64", size=8 * 1024 * 1024)
    _write_rom(library_root / "Chrono Trigger (USA).sfc", size=4 * 1024 * 1024)
    _write_rom(library_root / "irrelevant.txt")

    res = client.post(f"/api/import/scan?path={library_root}")
    assert res.status_code == 200
    body = res.json()
    by_path = {c["file_path"]: c for c in body}

    n64 = next(c for c in body if c["file_path"].endswith(".z64"))
    assert n64["proposed_platform_slug"] == "n64"
    assert n64["file_size"] == 8 * 1024 * 1024
    assert n64["proposed_title"] == "Super Mario 64"

    snes = next(c for c in body if c["file_path"].endswith(".sfc"))
    assert snes["proposed_platform_slug"] == "snes"

    txt = next(c for c in body if c["file_path"].endswith(".txt"))
    assert txt["proposed_platform_slug"] is None
    assert by_path  # silences linter


def test_scan_proposes_existing_game_match(client, library_root):
    client.post(
        "/api/games", json={"title": "Super Mario 64", "platform_slug": "n64"}
    )
    _write_rom(library_root / "Super Mario 64 (USA).z64")
    res = client.post(f"/api/import/scan?path={library_root}").json()
    sm64 = next(c for c in res if c["file_path"].endswith(".z64"))
    assert sm64["proposed_game_id"] is not None


def test_scan_404_on_missing_path(client, library_root):
    missing = library_root / "nope"
    res = client.post(f"/api/import/scan?path={missing}")
    assert res.status_code == 404


def test_scan_400_outside_data_dir(client):
    res = client.post("/api/import/scan?path=/etc")
    assert res.status_code == 400


def test_run_creates_editions_for_matched_files(client, library_root):
    g = client.post(
        "/api/games", json={"title": "Super Mario 64", "platform_slug": "n64"}
    ).json()
    rom = library_root / "Super Mario 64 (USA).z64"
    _write_rom(rom, size=8_000_000)

    res = client.post(
        "/api/import/run",
        json={"file_paths": [str(rom)]},
    )
    assert res.status_code == 200
    body = res.json()
    assert len(body["imported"]) == 1
    assert body["skipped"] == []

    detail = client.get(f"/api/games/{g['id']}").json()
    assert len(detail["editions"]) == 1
    edition = detail["editions"][0]
    assert edition["region"] == "USA"
    assert edition["source"] == "manual"
    assert edition["file_size"] == 8_000_000


def test_run_skips_unmatched(client, library_root):
    rom = library_root / "Some Random ROM.nes"
    _write_rom(rom)
    res = client.post(
        "/api/import/run", json={"file_paths": [str(rom)]}
    ).json()
    assert res["imported"] == []
    assert str(rom) in res["skipped"]


def test_run_extracts_revision(client, library_root):
    client.post(
        "/api/games", json={"title": "Final Fantasy VI", "platform_slug": "snes"}
    )
    rom = library_root / "Final Fantasy VI (USA) (Rev A).sfc"
    _write_rom(rom)
    client.post("/api/import/run", json={"file_paths": [str(rom)]})

    games = client.get("/api/games?platform=snes").json()
    detail = client.get(f"/api/games/{games[0]['id']}").json()
    assert detail["editions"][0]["revision"] == "Rev A"
