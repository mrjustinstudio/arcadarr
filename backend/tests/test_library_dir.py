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
    # Arcadarr works without a library (files stay where they land).
    assert body["checks"]["library"]["ok"] is True
    assert body["status"] == "ok"


def _read_only(monkeypatch, tmp_path):
    lib = tmp_path / "ro-lib"
    lib.mkdir()
    monkeypatch.setattr(config.settings, "library_dir", lib)
    monkeypatch.setattr(library_dir.os, "access", lambda *a, **k: False)


def test_read_only_library_fails_when_arcadarr_files_imports(client, monkeypatch, tmp_path):
    _read_only(monkeypatch, tmp_path)
    body = client.get("/api/system/health").json()
    assert body["checks"]["library"]["ok"] is False
    assert "can't write" in body["checks"]["library"]["message"]
    assert body["status"] == "degraded"


def test_read_only_in_place_library_is_ok(client, monkeypatch, tmp_path):
    _read_only(monkeypatch, tmp_path)
    runtime_config.set_value(library_dir.ORGANIZE_KEY, "false")
    body = client.get("/api/system/health").json()
    check = body["checks"]["library"]
    assert check["ok"] is True and check["read_only"] is True
    assert check["message"] == "Read-only (in-place library)."
    assert body["status"] == "ok"


def test_missing_library_folder_fails(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config.settings, "library_dir", tmp_path / "gone")
    body = client.get("/api/system/health").json()
    assert body["checks"]["library"]["ok"] is False
    assert body["status"] == "degraded"


def test_in_place_library_leaves_imports_where_they_land(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from arcadarr.services import import_pipeline

    monkeypatch.setattr(config.settings, "library_dir", tmp_path / "in-place-lib")
    runtime_config.set_value(library_dir.ORGANIZE_KEY, "false")
    src = tmp_path / "dl" / "game.sfc"
    src.parent.mkdir()
    src.write_bytes(b"rom")
    res = import_pipeline._organise(
        None, src, game=SimpleNamespace(), platform=SimpleNamespace(), edition=SimpleNamespace()
    )
    assert res.method == "in-place" and res.target == src
    assert not (tmp_path / "in-place-lib").exists()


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
