"""arcadarr CLI subcommands.

Each test invokes ``cli.dispatch`` directly with a fake argv. We avoid
the real metadata providers (no network) by monkeypatching
``metadata.search_metadata`` for the search / add subcommands.
"""

from __future__ import annotations

import json
from io import StringIO

import pytest

from arcadarr import cli


def _run(monkeypatch, capsys, argv):
    """Convenience: run the dispatcher with argv, capture stdout, return rc + text."""
    rc = cli.dispatch(argv)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


# ---------- platforms ----------


def test_platforms_list(client, capsys, monkeypatch):
    rc, out, _ = _run(monkeypatch, capsys, ["platforms"])
    assert rc == 0
    # Default seed includes SNES.
    assert "snes" in out
    # Enabled marker.
    assert "✓" in out


def test_platforms_disable_then_enable(client, capsys, monkeypatch):
    rc, _, _ = _run(monkeypatch, capsys, ["platforms", "--disable", "snes"])
    assert rc == 0
    rc, out, _ = _run(monkeypatch, capsys, ["platforms"])
    # Disabled lines start with a space rather than ✓.
    snes_line = next(line for line in out.splitlines() if "snes" in line)
    assert not snes_line.lstrip().startswith("✓")

    rc, _, _ = _run(monkeypatch, capsys, ["platforms", "--enable", "snes"])
    assert rc == 0


def test_platforms_unknown_slug_errors(client, capsys, monkeypatch):
    rc, _, err = _run(monkeypatch, capsys, ["platforms", "--enable", "nope-zz"])
    assert rc == 2
    assert "Unknown platform" in err


# ---------- search ----------


def test_search_no_results_returns_1(client, capsys, monkeypatch):
    from arcadarr import metadata

    monkeypatch.setattr(metadata, "search_metadata", lambda q, platform_slug=None: [])
    rc, out, _ = _run(monkeypatch, capsys, ["search", "Mario"])
    assert rc == 1
    assert "No matches" in out


def test_search_pretty_print(client, capsys, monkeypatch):
    from arcadarr import metadata

    class FakeC:
        provider = "igdb"; provider_id = "1"
        title = "Chrono Trigger"; platform_slug = "snes"
        release_date = "1995-08-22"
        developer = "Square"; publisher = "Square"
        cover_url = None; description = None; raw = {}; score = 0.9

    monkeypatch.setattr(metadata, "search_metadata",
                        lambda q, platform_slug=None: [FakeC()])
    rc, out, _ = _run(monkeypatch, capsys, ["search", "Chrono"])
    assert rc == 0
    assert "Chrono Trigger" in out
    assert "snes" in out


def test_search_json(client, capsys, monkeypatch):
    from arcadarr import metadata

    class FakeC:
        provider = "igdb"; provider_id = "42"
        title = "Mario"; platform_slug = "snes"
        release_date = "1990"; developer = "N"; publisher = "N"
        cover_url = None; description = None; raw = {}; score = 0.7

    monkeypatch.setattr(metadata, "search_metadata",
                        lambda q, platform_slug=None: [FakeC()])
    rc, out, _ = _run(monkeypatch, capsys, ["search", "Mario", "--json"])
    assert rc == 0
    parsed = json.loads(out)
    assert parsed[0]["title"] == "Mario"
    assert parsed[0]["provider"] == "igdb"


# ---------- backup ----------


@pytest.mark.requires_sqlite
def test_backup_subcommand(client, capsys, monkeypatch):
    rc, out, _ = _run(monkeypatch, capsys, ["backup"])
    assert rc == 0
    assert "Wrote" in out or "Backup skipped" in out


# ---------- queue ----------


def test_queue_empty(client, capsys, monkeypatch):
    rc, out, _ = _run(monkeypatch, capsys, ["queue"])
    assert rc == 0
    assert "Queue is empty" in out


# ---------- lists-export ----------


def test_lists_export_returns_valid_json(client, capsys, monkeypatch):
    rc, out, _ = _run(monkeypatch, capsys, ["lists-export"])
    assert rc == 0
    parsed = json.loads(out)
    assert parsed["version"] == 1
    assert "games" in parsed


def test_lists_export_pretty_indents(client, capsys, monkeypatch):
    rc, out, _ = _run(monkeypatch, capsys, ["lists-export", "--pretty"])
    assert rc == 0
    # Pretty output has indentation; one-line output doesn't.
    assert "\n  " in out


# ---------- settings ----------


def test_settings_set_then_get(client, capsys, monkeypatch):
    rc, _, _ = _run(monkeypatch, capsys, [
        "settings", "set", "--key", "library.template", "--value", "{title}{ext}",
    ])
    assert rc == 0
    rc, out, _ = _run(monkeypatch, capsys, [
        "settings", "get", "--key", "library.template",
    ])
    assert rc == 0
    assert "{title}{ext}" in out


def test_settings_set_rejects_non_allowlisted_key(client, capsys, monkeypatch):
    rc, _, err = _run(monkeypatch, capsys, [
        "settings", "set", "--key", "evil.injected", "--value", "x",
    ])
    assert rc == 2
    assert "non-allowlisted" in err


def test_settings_get_masks_secret_keys(client, capsys, monkeypatch):
    from arcadarr import runtime_config

    runtime_config.set_value("metadata.igdb.client_secret", "very-secret")
    rc, out, _ = _run(monkeypatch, capsys, [
        "settings", "get", "--key", "metadata.igdb.client_secret",
    ])
    assert rc == 0
    assert "very-secret" not in out
    assert "***" in out


# ---------- add (manual path) ----------


def test_add_manual_creates_game(client, capsys, monkeypatch):
    rc, out, _ = _run(monkeypatch, capsys, [
        "add", "Some Obscure Title", "--platform", "snes", "--manual",
    ])
    assert rc == 0
    assert "Created game id=" in out


def test_add_manual_requires_platform(client, capsys, monkeypatch):
    from arcadarr import metadata

    monkeypatch.setattr(metadata, "search_metadata", lambda q, platform_slug=None: [])
    rc, _, err = _run(monkeypatch, capsys, ["add", "x", "--manual"])
    assert rc == 2
    assert "--platform" in err


def test_add_unknown_platform_errors(client, capsys, monkeypatch):
    rc, _, err = _run(monkeypatch, capsys, [
        "add", "x", "--platform", "nope-zz", "--manual",
    ])
    assert rc == 2
    assert "Unknown platform" in err


# ---------- dispatcher ----------


def test_dispatch_unknown_command_returns_minus_one(monkeypatch, capsys):
    rc = cli.dispatch(["serve"])  # serve is recognised but not in COMMANDS
    assert rc == -1
