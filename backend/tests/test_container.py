"""The Docker image runs as PUID:PGID, not root, and keeps existing data
folders working."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENTRYPOINT = ROOT / "docker" / "entrypoint.sh"


def _dockerfile() -> str:
    return (ROOT / "Dockerfile").read_text(encoding="utf-8")


def test_image_starts_through_the_entrypoint():
    text = _dockerfile()
    assert "COPY docker/entrypoint.sh /usr/local/bin/arcadarr-entrypoint" in text
    assert 'ENTRYPOINT ["tini", "--", "arcadarr-entrypoint"]' in text
    for env in ("PUID=1000", "PGID=1000", "UMASK=022", "ARCADARR_LIBRARY_DIR=/library"):
        assert env in text, env


def test_entrypoint_has_unix_line_endings():
    assert b"\r\n" not in ENTRYPOINT.read_bytes()
    assert ENTRYPOINT.read_text(encoding="utf-8").startswith("#!/bin/sh\n")


def test_entrypoint_drops_to_puid_pgid():
    text = ENTRYPOINT.read_text(encoding="utf-8")
    assert 'exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups -- "$@"' in text
    assert 'PUID="${PUID:-1000}"' in text
    assert 'PGID="${PGID:-1000}"' in text


def test_entrypoint_keeps_root_when_asked_or_already_non_root():
    text = ENTRYPOINT.read_text(encoding="utf-8")
    assert 'if [ "$(id -u)" != "0" ] || [ "$PUID" = "0" ]; then\n    exec "$@"' in text


def test_entrypoint_hands_old_root_owned_data_over():
    # Images before 0.11 ran as root: the data folder is chowned once,
    # only when something in it isn't PUID:PGID's.
    text = ENTRYPOINT.read_text(encoding="utf-8")
    assert '! -user "$PUID" -o ! -group "$PGID"' in text
    assert 'chown -R "$PUID:$PGID" "$DATA_DIR"' in text


def test_entrypoint_never_changes_the_library():
    text = ENTRYPOINT.read_text(encoding="utf-8")
    assert "chown" not in text.split("ARCADARR_LIBRARY_DIR", 1)[1]


def test_compose_files_pass_puid_pgid():
    for rel in ("docker-compose.yml", "docker-compose.example.yml", "dist/unraid/arcadarr.xml"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "PUID" in text and "PGID" in text, rel


def test_every_build_stage_has_the_real_version_file():
    # hatch reads the version from arcadarr/__init__.py. An empty stand-in
    # (`touch arcadarr/__init__.py`) breaks any stage that builds the
    # package, and Synology's classic builder builds every stage.
    text = _dockerfile()
    assert "touch arcadarr/__init__.py" not in text
    stages = text.split("\nFROM ")[1:]
    for stage in stages:
        if "pip wheel" in stage or "pip install --no-cache-dir -e" in stage:
            assert "COPY backend/" in stage, stage.splitlines()[0]


def test_no_unused_build_stage():
    # The classic builder (Synology) builds every stage even when nothing
    # copies from it; an unused stage only adds time and failure points.
    import re

    text = _dockerfile()
    names = re.findall(r"^FROM \S+ AS (\S+)", text, re.M)
    final = names[-1]
    for name in names:
        if name != final:
            assert f"--from={name}" in text, f"stage {name} is never used"


def test_image_uses_npm_ci_and_no_stray_port_variable():
    text = _dockerfile()
    assert "npm install" not in text
    assert "RUN npm ci" in text
    # The app reads ARCADARR_PORT; a bare PORT does nothing.
    assert "PORT=6502" not in text.replace("ARCADARR_PORT=6502", "")


def test_dockerignore_keeps_env_files_out():
    text = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in text and "**/.env" in text
