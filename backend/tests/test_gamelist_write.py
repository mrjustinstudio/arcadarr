"""services/gamelist — write ES-DE / EmulationStation gamelists to disk."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from arcadarr import runtime_config
from arcadarr.models import Edition, Game, VerificationStatus
from arcadarr.services import gamelist

SNES_FOLDER = "Nintendo - Super Nintendo Entertainment System"


def _add(session, platform, title, rel_path, *, library, **game_kwargs):
    g = Game(title=title, slug=title.lower().replace(" ", "-"), platform_id=platform.id, **game_kwargs)
    session.add(g)
    session.commit()
    path = library / SNES_FOLDER / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"rom")
    session.add(
        Edition(
            game_id=g.id,
            file_path=str(path),
            file_size=3,
            region="USA",
            verification_status=VerificationStatus.UNVERIFIED,
            quality_score=10,
        )
    )
    session.commit()
    return g


def _games(path):
    root = ET.parse(path).getroot()
    assert root.tag == "gameList"
    return {g.findtext("path"): g for g in root.findall("game")}


def test_writes_next_to_roms_by_default(session, sample_platform, isolated_data_dir):
    library = isolated_data_dir / "library"
    _add(session, sample_platform, "Chrono Trigger", "Chrono Trigger.sfc", library=library,
         publisher="Square", description="Time travel &amp; more", rating=96)
    _add(session, sample_platform, "Earthbound", "Sub/Earthbound.sfc", library=library)

    result = gamelist.write_platform(session, sample_platform)

    target = library / SNES_FOLDER / "gamelist.xml"
    assert result == {"ok": True, "platform": "snes", "path": str(target), "games": 2}
    games = _games(target)
    assert set(games) == {"./Chrono Trigger.sfc", "./Sub/Earthbound.sfc"}
    ct = games["./Chrono Trigger.sfc"]
    assert ct.findtext("name") == "Chrono Trigger"
    assert ct.findtext("publisher") == "Square"
    assert ct.findtext("desc") == "Time travel & more"  # entities decoded once
    assert ct.findtext("rating") == "0.9600"
    assert not (library / SNES_FOLDER / "gamelist.xml.part").exists()


def test_writes_to_es_de_gamelists_folder(session, sample_platform, isolated_data_dir, tmp_path):
    library = isolated_data_dir / "library"
    _add(session, sample_platform, "Chrono Trigger", "Chrono Trigger.sfc", library=library)
    es_dir = tmp_path / "ES-DE" / "gamelists"
    runtime_config.set_value(gamelist.DIRECTORY_KEY, str(es_dir))

    result = gamelist.write_platform(session, sample_platform)

    target = es_dir / SNES_FOLDER / "gamelist.xml"
    assert result["ok"] and result["path"] == str(target)
    # Paths stay relative to the ROM folder, as ES-DE expects.
    assert set(_games(target)) == {"./Chrono Trigger.sfc"}
    assert not (library / SNES_FOLDER / "gamelist.xml").exists()


def test_merge_keeps_unknown_games_and_front_end_fields(session, sample_platform, isolated_data_dir):
    library = isolated_data_dir / "library"
    _add(
        session, sample_platform, "Chrono Trigger", "Chrono Trigger.sfc", library=library, publisher="Square"
    )
    target = library / SNES_FOLDER / "gamelist.xml"
    target.write_text(
        '<?xml version="1.0"?>\n<gameList>\n'
        "<game><path>./Chrono Trigger.sfc</path><name>Old name</name>"
        "<playcount>7</playcount><favorite>true</favorite><video>./media/ct.mp4</video></game>\n"
        "<game><path>./Homebrew.sfc</path><name>My Homebrew</name></game>\n"
        "</gameList>\n",
        encoding="utf-8",
    )

    assert gamelist.write_platform(session, sample_platform)["ok"]

    games = _games(target)
    assert set(games) == {"./Chrono Trigger.sfc", "./Homebrew.sfc"}
    ct = games["./Chrono Trigger.sfc"]
    assert ct.findtext("name") == "Chrono Trigger"
    assert ct.findtext("publisher") == "Square"
    assert ct.findtext("playcount") == "7"
    assert ct.findtext("favorite") == "true"
    assert ct.findtext("video") == "./media/ct.mp4"
    assert games["./Homebrew.sfc"].findtext("name") == "My Homebrew"


def test_merge_is_stable_when_run_twice(session, sample_platform, isolated_data_dir):
    library = isolated_data_dir / "library"
    _add(session, sample_platform, "Chrono Trigger", "Chrono Trigger.sfc", library=library)
    gamelist.write_platform(session, sample_platform)
    target = library / SNES_FOLDER / "gamelist.xml"
    first = target.read_text(encoding="utf-8")
    gamelist.write_platform(session, sample_platform)
    assert target.read_text(encoding="utf-8") == first


def test_broken_existing_file_is_left_alone(session, sample_platform, isolated_data_dir):
    library = isolated_data_dir / "library"
    _add(session, sample_platform, "Chrono Trigger", "Chrono Trigger.sfc", library=library)
    target = library / SNES_FOLDER / "gamelist.xml"
    target.write_text("<gameList><game>", encoding="utf-8")

    result = gamelist.write_platform(session, sample_platform)

    assert result["ok"] is False
    assert "left alone" in result["error"]
    assert target.read_text(encoding="utf-8") == "<gameList><game>"


def test_an_existing_file_with_a_doctype_is_left_alone(session, sample_platform, isolated_data_dir):
    """Someone else may have written gamelist.xml (EmulationStation, a
    scraper): it's checked as an import is, so an entity bomb isn't read."""
    library = isolated_data_dir / "library"
    _add(session, sample_platform, "Chrono Trigger", "Chrono Trigger.sfc", library=library)
    target = library / SNES_FOLDER / "gamelist.xml"
    bomb = (
        '<?xml version="1.0"?><!DOCTYPE g [<!ENTITY a "aaaaaaaaaa">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]><gameList><game><name>&b;</name></game></gameList>'
    )
    target.write_text(bomb, encoding="utf-8")

    result = gamelist.write_platform(session, sample_platform)

    assert result["ok"] is False and "left alone" in result["error"]
    assert target.read_text(encoding="utf-8") == bomb


def test_games_outside_the_rom_folder_are_left_out(session, sample_platform, isolated_data_dir, tmp_path):
    library = isolated_data_dir / "library"
    _add(session, sample_platform, "Chrono Trigger", "Chrono Trigger.sfc", library=library)
    stray = tmp_path / "downloads" / "Stray.sfc"
    stray.parent.mkdir()
    stray.write_bytes(b"x")
    g = Game(title="Stray", slug="stray", platform_id=sample_platform.id)
    session.add(g)
    session.commit()
    session.add(Edition(game_id=g.id, file_path=str(stray), file_size=1, region="USA",
                        verification_status=VerificationStatus.UNVERIFIED, quality_score=1))
    session.commit()

    result = gamelist.write_platform(session, sample_platform)
    assert result["games"] == 1
    assert set(_games(library / SNES_FOLDER / "gamelist.xml")) == {"./Chrono Trigger.sfc"}


def test_no_library_dir_reports_failure(session, sample_platform, monkeypatch):
    from arcadarr import config

    monkeypatch.setattr(config.settings, "library_dir", None)
    result = gamelist.write_platform(session, sample_platform)
    assert result["ok"] is False and "library folder" in result["error"]


def test_after_import_is_off_by_default(session, sample_platform):
    assert gamelist.after_import(session, sample_platform) == {"skipped": True, "reason": "not enabled"}


def test_write_all_endpoint(client, session, sample_platform, isolated_data_dir):
    library = isolated_data_dir / "library"
    _add(session, sample_platform, "Chrono Trigger", "Chrono Trigger.sfc", library=library)

    res = client.post("/api/platforms/gamelists/write")

    assert res.status_code == 200
    body = res.json()
    assert body["written"] == 1
    assert body["results"][0]["platform"] == "snes"
    assert (library / SNES_FOLDER / "gamelist.xml").exists()


def test_settings_keys_are_writable(client, tmp_path):
    res = client.put(
        "/api/settings",
        json={"values": {"gamelist.auto_write": "true", "gamelist.directory": str(tmp_path)}},
    )
    assert res.status_code == 200
    values = client.get("/api/settings").json()["values"]
    assert values["gamelist.auto_write"] == "true"


def test_import_updates_gamelist_when_enabled(client, isolated_data_dir):
    library = isolated_data_dir / "library"
    runtime_config.set_value(gamelist.AUTO_WRITE_KEY, "true")
    rom = isolated_data_dir / "incoming" / "Chrono Trigger (USA).sfc"
    rom.parent.mkdir()
    rom.write_bytes(b"\x01" * 2048)
    client.post("/api/games", json={"title": "Chrono Trigger", "platform_slug": "snes"})

    client.post("/api/import/run", json={"file_paths": [str(rom)]})

    folder = client.get("/api/platforms/snes").json()["folder_name"]
    target = library / folder / "gamelist.xml"
    assert target.exists()
    names = [g.findtext("name") for g in ET.parse(target).getroot().findall("game")]
    assert names == ["Chrono Trigger"]


def test_import_leaves_gamelist_alone_when_disabled(client, isolated_data_dir):
    library = isolated_data_dir / "library"
    rom = isolated_data_dir / "incoming" / "Chrono Trigger (USA).sfc"
    rom.parent.mkdir()
    rom.write_bytes(b"\x01" * 2048)
    client.post("/api/games", json={"title": "Chrono Trigger", "platform_slug": "snes"})

    client.post("/api/import/run", json={"file_paths": [str(rom)]})

    assert not list(library.rglob("gamelist.xml"))
