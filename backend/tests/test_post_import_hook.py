"""services/post_import_hook — Steam ROM Manager / EmuDeck trigger file."""

from __future__ import annotations

import json

from arcadarr import runtime_config
from arcadarr.services import post_import_hook


def test_skipped_when_unconfigured():
    runtime_config.delete(post_import_hook.TRIGGER_PATH_KEY)
    result = post_import_hook.write(
        game_title="Mario", platform_slug="snes", file_path="/lib/Mario.sfc",
    )
    assert result == {"skipped": True, "reason": "not configured"}


def test_writes_relative_path_under_data_dir(isolated_data_dir):
    runtime_config.set_value(
        post_import_hook.TRIGGER_PATH_KEY,
        "triggers/scan.json",
    )
    result = post_import_hook.write(
        game_title="Chrono Trigger",
        platform_slug="snes",
        file_path="/lib/CT.sfc",
    )
    assert result["ok"] is True
    target = isolated_data_dir / "triggers" / "scan.json"
    assert target.exists()
    payload = json.loads(target.read_text())
    assert payload["title"] == "Chrono Trigger"
    assert payload["platform"] == "snes"
    assert payload["file"] == "/lib/CT.sfc"


def test_writes_absolute_path(isolated_data_dir, tmp_path):
    abs_target = tmp_path / "external_watch.json"
    runtime_config.set_value(post_import_hook.TRIGGER_PATH_KEY, str(abs_target))

    post_import_hook.write(
        game_title="X", platform_slug="snes", file_path="/lib/X.sfc",
    )
    assert abs_target.exists()


def test_overwrites_on_each_call(isolated_data_dir, tmp_path):
    target = tmp_path / "trigger.json"
    runtime_config.set_value(post_import_hook.TRIGGER_PATH_KEY, str(target))

    post_import_hook.write(
        game_title="First", platform_slug="snes", file_path="/lib/A.sfc",
    )
    post_import_hook.write(
        game_title="Second", platform_slug="n64", file_path="/lib/B.z64",
    )
    payload = json.loads(target.read_text())
    assert payload["title"] == "Second"
    assert payload["platform"] == "n64"
