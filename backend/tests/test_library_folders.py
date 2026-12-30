"""Several library folders (services/library_folders.py, api/library_folders.py).

Every folder here is a temporary folder; no real library is touched.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest
from sqlalchemy import text

from arcadarr import config, db, migrations, runtime_config
from arcadarr.models import Edition, Game, LibraryFolder, Platform
from arcadarr.services import library_folders as lf

FIXTURE = Path(__file__).parent / "fixtures" / "arcadarr-v0.11.0.db"


@pytest.fixture(autouse=True)
def _fresh_probes():
    lf.forget_probes()
    yield
    lf.forget_probes()


@pytest.fixture
def other(tmp_path_factory):
    """A second folder outside the data folder (tests' data folder holds folder 1)."""
    return tmp_path_factory.mktemp("roms2")


# ---- migration ----------------------------------------------------------------


@pytest.mark.requires_sqlite
def test_v0110_upgrade_makes_folder_1_and_moves_nothing(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    shutil.copy(FIXTURE, data / "arcadarr.db")
    library = tmp_path / "lib"
    (library / "SNES").mkdir(parents=True)
    rom = library / "SNES" / "Fixture Quest.sfc"
    rom.write_bytes(b"made-up rom")
    monkeypatch.setattr(config.settings, "data_dir", data)
    monkeypatch.setattr(config.settings, "library_dir", library)
    db.reset_engine()
    try:
        db.init_db()
        engine = db.get_engine()
        assert migrations.current_version(engine) == migrations.latest_version()
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT id, name, path, read_only FROM library_folders")).all()
            assert [tuple(r) for r in rows] == [(1, "Main", None, 0)]
            # Nothing chose a folder; the editions still point where they did.
            assert (
                conn.execute(text("SELECT COUNT(*) FROM game WHERE library_folder_id IS NOT NULL")).scalar()
                == 0
            )
            assert conn.execute(text("SELECT COUNT(*) FROM edition")).scalar() == 1
        assert rom.read_bytes() == b"made-up rom"
        # A backup was taken before the upgrade.
        assert list((data / "backups").glob("*before*.db.gz"))
        with db.SessionLocal() as s:
            main = s.get(LibraryFolder, 1)
            assert lf.path_of(main) == library  # folder 1 follows the setting
    finally:
        db.reset_engine()


def test_folder_1_follows_the_library_setting(session, tmp_path, monkeypatch):
    main = lf.ensure_main(session)
    assert lf.path_of(main) == tmp_path / "library"
    monkeypatch.setattr(config.settings, "library_dir", tmp_path / "elsewhere")
    assert lf.path_of(main) == tmp_path / "elsewhere"
    monkeypatch.setattr(config.settings, "library_dir", None)
    assert lf.path_of(main) is None
    assert lf.online(main, session) is True  # nothing to reach yet


# ---- where new files go -----------------------------------------------------------


def _folder(session, path, *, name="Second", read_only=False):
    f = LibraryFolder(name=name, path=str(path), read_only=read_only)
    session.add(f)
    session.commit()
    return f


def test_target_order_game_then_system_then_default_then_main(session, sample_game, other, tmp_path_factory):
    second = _folder(session, other)
    third = _folder(session, tmp_path_factory.mktemp("roms3"), name="Third")
    game = session.get(Game, sample_game.id)
    assert lf.target_for(session, game).id == 1

    runtime_config.set_value(lf.DEFAULT_KEY, str(third.id))
    assert lf.target_for(session, game).id == third.id

    game.platform.library_folder_id = second.id
    session.commit()
    assert lf.target_for(session, game).id == second.id

    game.library_folder_id = third.id
    session.commit()
    assert lf.target_for(session, game).id == third.id
    assert lf.target_dir(game) == Path(third.path)


def test_read_only_and_unknown_choices_are_skipped(session, sample_game, other):
    ro = _folder(session, other, read_only=True)
    game = session.get(Game, sample_game.id)
    game.library_folder_id = ro.id
    game.platform.library_folder_id = 999
    session.commit()
    assert lf.target_for(session, game).id == 1


def test_folder_of_picks_the_deepest_and_relative_is_main(session, other):
    second = _folder(session, other)
    folders = lf.all_folders(session)
    assert lf.folder_of(other / "SNES" / "a.sfc", folders).id == second.id
    assert lf.folder_of(config.settings.library_dir / "SNES" / "a.sfc", folders).id == 1
    assert lf.folder_of("SNES/a.sfc", folders).id == 1
    assert lf.folder_of(Path(other).parent / "nowhere.sfc", folders) is None


# ---- online / offline ---------------------------------------------------------------


def test_a_missing_folder_with_games_is_offline(session, sample_game, other):
    second = _folder(session, other)
    (other / "a.sfc").write_bytes(b"x")
    session.add(Edition(game_id=sample_game.id, file_path=str(other / "a.sfc"), file_size=1))
    session.commit()
    assert lf.online(second, session) is True
    shutil.rmtree(other)
    lf.forget_probes()
    assert lf.online(second, session) is False
    assert lf.state(session).offline_path(other / "a.sfc") is True


def test_an_empty_folder_that_had_games_is_offline(session, sample_game, other):
    """An unmounted share often shows as an empty folder."""
    second = _folder(session, other)
    session.add(Edition(game_id=sample_game.id, file_path=str(other / "a.sfc"), file_size=1))
    session.commit()
    assert lf.online(second, session) is False
    (other / "a.sfc").write_bytes(b"x")
    lf.forget_probes()
    assert lf.online(second, session) is True


def test_an_empty_new_folder_is_online(session, other):
    assert lf.online(_folder(session, other), session) is True


def test_a_folder_that_does_not_answer_counts_as_offline(session, other, monkeypatch):
    monkeypatch.setattr(lf, "PROBE_SECONDS", 0.2)

    def hangs(root):
        time.sleep(2)
        return True

    hangs.__name__ = "_lists_something"
    monkeypatch.setattr(lf, "_lists_something", hangs)
    f = _folder(session, other)
    started = time.monotonic()
    assert lf.offline_reason(f, session) == "checking"  # not offline yet: a drive may be waking
    assert time.monotonic() - started < 1.5
    monkeypatch.setattr(lf, "OFFLINE_AFTER", 0)
    assert lf.offline_reason(f, session) == "hung"


# ---- path checks ----------------------------------------------------------------------


def test_new_path_rules(session, other, tmp_path):
    _folder(session, other)
    with pytest.raises(lf.FolderError, match="full path"):
        lf.check_new_path(session, "relative/roms")
    with pytest.raises(lf.FolderError, match="isn't a folder"):
        lf.check_new_path(session, str(other.parent / "not-there"))
    with pytest.raises(lf.FolderError, match="data folder"):
        lf.check_new_path(session, str(tmp_path))  # the data folder
    inner = other / "inner"
    inner.mkdir()
    with pytest.raises(lf.FolderError, match="inside"):
        lf.check_new_path(session, str(inner))
    with pytest.raises(lf.FolderError, match="holds"):
        lf.check_new_path(session, str(other.parent))


# ---- API -----------------------------------------------------------------------------------


def test_api_list_add_change_remove(client, other):
    body = client.get("/api/library-folders").json()
    assert [f["id"] for f in body["folders"]] == [1]
    main = body["folders"][0]
    assert main["main"] and main["default"] and main["online"] and not main["read_only"]
    assert main["free_bytes"] and main["total_bytes"]

    r = client.post("/api/library-folders", json={"name": "Archive", "path": str(other)})
    assert r.status_code == 201, r.text
    fid = r.json()["id"]
    assert r.json()["path"] == str(other)

    r = client.post("/api/library-folders", json={"name": "Again", "path": str(other)})
    assert r.status_code == 400 and "inside" in r.json()["detail"]

    r = client.patch(f"/api/library-folders/{fid}", json={"name": "Old NAS", "read_only": True})
    assert r.status_code == 200 and r.json()["read_only"] is True

    r = client.put("/api/library-folders/defaults", json={"default": fid})
    assert r.status_code == 400 and "read-only" in r.json()["detail"]

    assert client.delete(f"/api/library-folders/{fid}").status_code == 204
    assert [f["id"] for f in client.get("/api/library-folders").json()["folders"]] == [1]


def test_api_main_folder_is_fixed(client):
    assert client.patch("/api/library-folders/1", json={"path": "/x"}).status_code == 400
    assert client.patch("/api/library-folders/1", json={"read_only": True}).status_code == 400
    assert client.delete("/api/library-folders/1").status_code == 400
    r = client.patch("/api/library-folders/1", json={"name": "Home"})
    assert r.status_code == 200 and r.json()["name"] == "Home"


def test_api_defaults_per_system(client, sample_platform, other):
    fid = client.post("/api/library-folders", json={"name": "Two", "path": str(other)}).json()["id"]
    r = client.put("/api/library-folders/defaults", json={"default": fid, "systems": {"snes": 1}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["defaults"] == {"default": fid, "systems": {"snes": 1}}
    folders = {f["id"]: f for f in body["folders"]}
    assert folders[fid]["default"] and folders[1]["systems"] == ["snes"]

    r = client.put("/api/library-folders/defaults", json={"systems": {"snes": None}})
    assert r.json()["defaults"] == {"default": fid, "systems": {}}
    r = client.put("/api/library-folders/defaults", json={"systems": {"no-such": 1}})
    assert r.status_code == 400


def test_api_folder_with_games_cannot_be_removed_or_moved(
    client, session, sample_game, other, tmp_path_factory
):
    fid = client.post("/api/library-folders", json={"name": "Two", "path": str(other)}).json()["id"]
    (other / "a.sfc").write_bytes(b"x")
    session.add(Edition(game_id=sample_game.id, file_path=str(other / "a.sfc"), file_size=1))
    session.commit()
    r = client.delete(f"/api/library-folders/{fid}")
    assert r.status_code == 400 and "never deleted" in r.json()["detail"]
    r = client.patch(f"/api/library-folders/{fid}", json={"path": str(tmp_path_factory.mktemp("roms9"))})
    assert r.status_code == 400 and "path stays" in r.json()["detail"]
    assert (other / "a.sfc").exists()


def test_removing_a_folder_clears_choices(client, session, sample_game, other):
    fid = client.post("/api/library-folders", json={"name": "Two", "path": str(other)}).json()["id"]
    client.put("/api/library-folders/defaults", json={"default": fid, "systems": {"snes": fid}})
    game = session.get(Game, sample_game.id)
    game.library_folder_id = fid
    session.commit()
    assert client.delete(f"/api/library-folders/{fid}").status_code == 204
    session.expire_all()
    assert session.get(Game, sample_game.id).library_folder_id is None
    assert session.get(Platform, game.platform_id).library_folder_id is None
    assert lf.default_id() is None
