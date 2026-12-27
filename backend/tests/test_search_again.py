"""A bad copy reported in a request app (Requestarr): list a game's files,
then Search again blocks the releases, takes the files out and searches."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from arcadarr import runtime_config
from arcadarr.models import (
    BlocklistEntry,
    CompanionFile,
    Edition,
    Game,
    GameStatus,
    Grab,
    GrabStatus,
)
from arcadarr.organize import recycle
from arcadarr.services import grab_sweep


@pytest.fixture
def searched(monkeypatch):
    calls: list[list[int]] = []

    def fake(*, cap=5, pacing_seconds=1.0, game_ids=None):
        calls.append(list(game_ids or []))
        return {}

    monkeypatch.setattr(grab_sweep, "run_grab_sweep", fake)
    return calls


def _owned(session, game, folder: Path, *, grabs=True):
    folder.mkdir(parents=True, exist_ok=True)
    cue = folder / "Game (Disc 1).cue"
    bin_ = folder / "Game (Disc 1).bin"
    disc2 = folder / "Game (Disc 2).chd"
    bin_.write_bytes(b"b" * 10)
    cue.write_text('FILE "Game (Disc 1).bin" BINARY\n', encoding="utf-8")
    disc2.write_bytes(b"c" * 20)
    e1 = Edition(game_id=game.id, file_path=str(cue), file_size=10, region="USA")
    e2 = Edition(game_id=game.id, file_path=str(disc2), file_size=20, region="USA")
    session.add_all([e1, e2])
    if grabs:
        for title in ("Game (USA) [Disc 1]", "Game (USA) [Disc 2]"):
            session.add(
                Grab(
                    game_id=game.id,
                    indexer_name="SomeIndexer",
                    release_title=title,
                    release_url="magnet:?xt=urn:btih:x",
                    status=GrabStatus.IMPORTED,
                )
            )
    game.status = GameStatus.OWNED
    game.search_misses = 3
    session.commit()
    session.add(CompanionFile(game_id=game.id, edition_id=e1.id, kind="save", name="save.srm", file_path="x"))
    session.commit()
    return cue, bin_, disc2


def test_listing_a_games_files(client, session, sample_game, isolated_data_dir):
    _owned(session, sample_game, isolated_data_dir / "library" / "Game")
    body = client.get(f"/api/games/{sample_game.id}/files").json()
    assert body["game_id"] == sample_game.id and body["title"] == "Chrono Trigger"
    assert [f["name"] for f in body["files"]] == ["Game (Disc 1).cue", "Game (Disc 2).chd"]
    assert body["files"][0]["region"] == "USA"
    assert body["releases"] == ["Game (USA) [Disc 2]", "Game (USA) [Disc 1]"]
    assert client.get("/api/games/999/files").status_code == 404


def test_search_again_deletes_when_no_recycle_bin_is_set(
    client, session, sample_game, isolated_data_dir, searched
):
    cue, bin_, disc2 = _owned(session, sample_game, isolated_data_dir / "library" / "Game")
    r = client.post(f"/api/games/{sample_game.id}/search-again", json={"reason": "Missing discs"})
    assert r.status_code == 200, r.text
    assert r.json() == {
        "blocked": ["Game (USA) [Disc 2]", "Game (USA) [Disc 1]"],
        "deleted": ["Game (Disc 1).cue", "Game (Disc 2).chd"],
        "searching": True,
    }
    assert not cue.exists() and not bin_.exists() and not disc2.exists()
    assert searched == [[sample_game.id]]
    session.expire_all()
    game = session.get(Game, sample_game.id)
    assert game.monitored and game.status == GameStatus.WANTED and game.search_misses == 0
    assert session.scalars(select(Edition)).all() == []
    extra = session.scalar(select(CompanionFile))
    assert extra is not None and extra.edition_id is None
    reasons = {e.reason for e in session.scalars(select(BlocklistEntry))}
    assert reasons == {"Reported as bad in Requestarr: Missing discs"}
    assert client.get(f"/api/games/{sample_game.id}/files").json()["files"] == []


def test_search_again_uses_the_recycle_bin(client, session, sample_game, isolated_data_dir, searched):
    root = isolated_data_dir / "recycle"
    runtime_config.set_value(recycle.SETTING_KEY, str(root))
    cue, bin_, disc2 = _owned(session, sample_game, isolated_data_dir / "library" / "Game", grabs=False)
    r = client.post(f"/api/games/{sample_game.id}/search-again", json={})
    assert r.json() == {
        "blocked": [],
        "deleted": ["Game (Disc 1).cue", "Game (Disc 2).chd"],
        "searching": True,
    }
    assert not cue.exists() and not bin_.exists() and not disc2.exists()
    moved = sorted(p.name for p in root.rglob("*") if p.is_file() and p.name != recycle.LOG_NAME)
    assert moved == ["Game (Disc 1).bin", "Game (Disc 1).cue", "Game (Disc 2).chd"]


def test_search_again_needs_files(client, sample_game, searched):
    r = client.post(f"/api/games/{sample_game.id}/search-again", json={})
    assert r.status_code == 404
    assert r.json()["detail"] == "Arcadarr has no files for that game."
    assert client.post("/api/games/999/search-again", json={}).status_code == 404
    assert searched == []


def test_nothing_changes_when_the_first_file_cant_be_deleted(
    client, session, sample_game, isolated_data_dir, searched, monkeypatch
):
    cue, _, disc2 = _owned(session, sample_game, isolated_data_dir / "library" / "Game")

    def broken(path, reason):
        raise PermissionError("read-only")

    monkeypatch.setattr(recycle, "remove", broken)
    r = client.post(f"/api/games/{sample_game.id}/search-again", json={})
    assert r.status_code == 500
    assert r.json()["detail"] == "Arcadarr couldn't delete Game (Disc 1).cue."
    assert cue.exists() and disc2.exists() and searched == []
    assert len(client.get(f"/api/games/{sample_game.id}/files").json()["files"]) == 2
    session.expire_all()
    assert session.scalars(select(BlocklistEntry)).all() == []


def test_a_read_only_library_changes_nothing(
    client, session, sample_game, isolated_data_dir, searched, monkeypatch
):
    from arcadarr.api import games as games_api

    cue, _, disc2 = _owned(session, sample_game, isolated_data_dir / "library" / "Game")
    monkeypatch.setattr(games_api, "_library_writable", lambda paths: False)
    assert client.get(f"/api/games/{sample_game.id}/files").json()["read_only"] is True
    r = client.post(f"/api/games/{sample_game.id}/search-again", json={})
    assert r.status_code == 409
    assert r.json()["detail"] == (
        "Arcadarr can't change the game library (it's read-only). Replace the file yourself, then Mark fixed."
    )
    assert cue.exists() and disc2.exists() and searched == []
    session.expire_all()
    assert session.scalars(select(BlocklistEntry)).all() == []
    assert session.get(Game, sample_game.id).search_misses == 3


def test_a_read_only_error_while_taking_out_changes_nothing(
    client, session, sample_game, isolated_data_dir, searched, monkeypatch
):
    import errno

    cue, _, _ = _owned(session, sample_game, isolated_data_dir / "library" / "Game")
    assert client.get(f"/api/games/{sample_game.id}/files").json()["read_only"] is False

    def read_only(path, reason):
        raise OSError(errno.EROFS, "Read-only file system")

    monkeypatch.setattr(recycle, "remove", read_only)
    r = client.post(f"/api/games/{sample_game.id}/search-again", json={})
    assert r.status_code == 409 and "read-only" in r.json()["detail"]
    assert cue.exists() and searched == []
    session.expire_all()
    assert session.scalars(select(BlocklistEntry)).all() == []
