"""The library folder: ARCADARR_LIBRARY_DIR, or the setup wizard's folder
on installs without the variable."""

from __future__ import annotations

from pathlib import Path

from arcadarr import config, runtime_config
from arcadarr.services import library_dir


def test_status_reports_the_folder(client, isolated_data_dir):
    body = client.get("/api/system/library-dir").json()
    assert body["path"] == str(isolated_data_dir / "library")
    assert body["exists"] is True
    assert body["writable"] is True


def test_no_folder(client, monkeypatch):
    monkeypatch.setattr(config.settings, "library_dir", None)
    monkeypatch.delenv("ARCADARR_LIBRARY_DIR", raising=False)
    body = client.get("/api/system/library-dir").json()
    assert body == {"path": None, "exists": False, "writable": False, "source": "none"}


def test_wizard_folder_is_saved_and_used(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config.settings, "library_dir", None)
    monkeypatch.delenv("ARCADARR_LIBRARY_DIR", raising=False)
    roms = tmp_path / "roms"
    roms.mkdir()
    res = client.post("/api/system/wizard/complete", json={"library_root": str(roms)})
    assert res.status_code == 200
    assert res.json()["library"]["path"] == str(roms)
    assert res.json()["library"]["source"] == "wizard"
    assert config.settings.library_dir == roms
    assert runtime_config.get_with_fallback(library_dir.LIBRARY_DIR_KEY) == str(roms)


def test_wizard_folder_that_doesnt_exist_isnt_used(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config.settings, "library_dir", None)
    monkeypatch.delenv("ARCADARR_LIBRARY_DIR", raising=False)
    res = client.post("/api/system/wizard/complete", json={"library_root": str(tmp_path / "nope")})
    assert res.status_code == 200
    assert res.json()["library"]["source"] == "none"
    assert config.settings.library_dir is None


def test_environment_wins_over_the_wizard(client, monkeypatch, tmp_path, isolated_data_dir):
    monkeypatch.setenv("ARCADARR_LIBRARY_DIR", str(isolated_data_dir / "library"))
    other = tmp_path / "other"
    other.mkdir()
    res = client.post("/api/system/wizard/complete", json={"library_root": str(other)})
    assert res.json()["library"]["source"] == "env"
    assert config.settings.library_dir == isolated_data_dir / "library"
    assert runtime_config.get_with_fallback(library_dir.LIBRARY_DIR_KEY) is None


def test_saved_folder_applied_at_start(monkeypatch, tmp_path):
    monkeypatch.setattr(config.settings, "library_dir", None)
    monkeypatch.delenv("ARCADARR_LIBRARY_DIR", raising=False)
    roms = tmp_path / "saved"
    roms.mkdir()
    runtime_config.set_value(library_dir.LIBRARY_DIR_KEY, str(roms))
    library_dir.apply_saved()
    assert config.settings.library_dir == Path(roms)


def test_saved_folder_ignored_when_gone(monkeypatch, tmp_path):
    monkeypatch.setattr(config.settings, "library_dir", None)
    monkeypatch.delenv("ARCADARR_LIBRARY_DIR", raising=False)
    runtime_config.set_value(library_dir.LIBRARY_DIR_KEY, str(tmp_path / "gone"))
    library_dir.apply_saved()
    assert config.settings.library_dir is None


def test_health_reports_the_library(client, monkeypatch):
    check = client.get("/api/system/health").json()["checks"]["library"]
    assert check["ok"] is True
    monkeypatch.setattr(config.settings, "library_dir", None)
    body = client.get("/api/system/health").json()
    assert body["checks"]["library"]["ok"] is False
    # Arcadarr works without a library, so it isn't "degraded" for that.
    assert body["status"] == "ok"


def test_docker_image_sets_the_library_folder():
    root = Path(__file__).resolve().parents[2]
    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    assert "ARCADARR_LIBRARY_DIR=/library" in dockerfile
    for rel in (
        "docker-compose.yml",
        "docker-compose.example.yml",
        "dist/casaos/arcadarr.yml",
        "dist/umbrel/arcadarr/docker-compose.yml",
        "dist/unraid/arcadarr.xml",
        "dist/helm/arcadarr/values.yaml",
    ):
        assert "ARCADARR_LIBRARY_DIR" in (root / rel).read_text(encoding="utf-8"), rel
