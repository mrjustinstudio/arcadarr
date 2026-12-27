"""ORM model tests."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError

from arcadarr.models import (
    Edition,
    EditionSource,
    Game,
    GameStatus,
    Grab,
    GrabStatus,
    Platform,
    Setting,
    VerificationStatus,
)


def test_create_platform(session):
    p = Platform(
        slug="nes",
        name="Nintendo Entertainment System",
        rom_extensions=[".nes"],
        folder_name="Nintendo - NES",
    )
    session.add(p)
    session.commit()
    assert p.id is not None
    assert p.region_priority == ["USA", "Europe", "Japan", "World"]


def test_platform_slug_is_unique(session):
    p1 = Platform(slug="dup", name="A", rom_extensions=[], folder_name="A")
    p2 = Platform(slug="dup", name="B", rom_extensions=[], folder_name="B")
    session.add_all([p1, p2])
    with pytest.raises(IntegrityError):
        session.commit()


def test_create_game_with_platform(sample_game, sample_platform):
    assert sample_game.platform_id == sample_platform.id
    assert sample_game.platform.slug == "snes"


def test_game_default_status_is_wanted(sample_game):
    assert sample_game.status == GameStatus.WANTED


def test_game_default_monitored_is_true(sample_game):
    assert sample_game.monitored is True


def test_game_genres_defaults_to_list(sample_game):
    assert sample_game.genres == []


def test_game_field_locks_defaults_to_list(sample_game):
    assert sample_game.field_locks == []


def test_create_edition(session, sample_game):
    e = Edition(
        game_id=sample_game.id,
        file_path="/library/snes/Chrono Trigger (USA).sfc",
        file_size=4 * 1024 * 1024,
        region="USA",
    )
    session.add(e)
    session.commit()
    assert e.id is not None
    assert e.verification_status == VerificationStatus.UNVERIFIED
    assert e.source == EditionSource.AUTO
    assert e.quality_score == 0


def test_edition_relationship(session, sample_game):
    e = Edition(game_id=sample_game.id, file_path="/x.sfc", region="USA")
    session.add(e)
    session.commit()
    session.refresh(sample_game)
    assert len(sample_game.editions) == 1
    assert sample_game.editions[0].file_path == "/x.sfc"


def test_create_grab(session, sample_game):
    g = Grab(
        game_id=sample_game.id,
        indexer_name="prowlarr/test",
        release_title="Chrono Trigger (USA).zip",
        release_url="magnet:?xt=urn:btih:abc",
        info_hash="abc123",
        size_bytes=4_000_000,
    )
    session.add(g)
    session.commit()
    assert g.id is not None
    assert g.status == GrabStatus.GRABBED


def test_grab_relationship(session, sample_game):
    g = Grab(
        game_id=sample_game.id,
        indexer_name="x",
        release_title="x",
        release_url="x",
    )
    session.add(g)
    session.commit()
    session.refresh(sample_game)
    assert len(sample_game.grabs) == 1


def test_setting_kv(session):
    s = Setting(key="metadata.igdb_client_id", value="abc")
    session.add(s)
    session.commit()
    fetched = session.get(Setting, "metadata.igdb_client_id")
    assert fetched.value == "abc"


def test_cascade_delete_game_drops_editions_and_grabs(session, sample_game):
    session.add(Edition(game_id=sample_game.id, file_path="/a", region="USA"))
    session.add(Grab(game_id=sample_game.id, indexer_name="i", release_title="t", release_url="u"))
    session.commit()
    session.delete(sample_game)
    session.commit()
    assert session.query(Edition).count() == 0
    assert session.query(Grab).count() == 0
