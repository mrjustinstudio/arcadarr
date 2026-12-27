"""PATCH /api/platforms/{slug}."""

from __future__ import annotations


def test_patch_folder_name(client):
    res = client.patch(
        "/api/platforms/snes",
        json={"folder_name": "My SNES Roms"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["folder_name"] == "My SNES Roms"
    # confirm persisted
    assert client.get("/api/platforms/snes").json()["folder_name"] == "My SNES Roms"


def test_patch_region_priority(client):
    res = client.patch(
        "/api/platforms/snes",
        json={"region_priority": ["Japan", "USA", "Europe"]},
    )
    assert res.status_code == 200
    assert res.json()["region_priority"] == ["Japan", "USA", "Europe"]


def test_patch_short_name_and_extensions(client):
    res = client.patch(
        "/api/platforms/snes",
        json={"short_name": "S-NES", "rom_extensions": [".sfc", ".smc", ".swc"]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["short_name"] == "S-NES"
    assert ".swc" in body["rom_extensions"]


def test_patch_unknown_platform_404(client):
    assert client.patch("/api/platforms/zxspectrum-bogus", json={}).status_code == 404


def test_patch_empty_folder_name_rejected(client):
    res = client.patch("/api/platforms/snes", json={"folder_name": "   "})
    assert res.status_code == 400


def test_patch_unset_fields_dont_clobber(client):
    # First mutate folder_name
    client.patch("/api/platforms/snes", json={"folder_name": "Custom"})
    # Then patch a different field — folder_name should remain
    res = client.patch("/api/platforms/snes", json={"short_name": "S"}).json()
    assert res["folder_name"] == "Custom"
    assert res["short_name"] == "S"


def test_patch_enabled_toggle(client):
    # Default is enabled.
    res = client.get("/api/platforms/snes").json()
    assert res.get("enabled", True) is True

    # Disable.
    res = client.patch("/api/platforms/snes", json={"enabled": False}).json()
    assert res["enabled"] is False
    assert client.get("/api/platforms/snes").json()["enabled"] is False

    # Re-enable.
    res = client.patch("/api/platforms/snes", json={"enabled": True}).json()
    assert res["enabled"] is True


def test_patch_enabled_alone_does_not_clobber(client):
    client.patch("/api/platforms/snes", json={"folder_name": "Keep"})
    res = client.patch("/api/platforms/snes", json={"enabled": False}).json()
    assert res["folder_name"] == "Keep"
    assert res["enabled"] is False
