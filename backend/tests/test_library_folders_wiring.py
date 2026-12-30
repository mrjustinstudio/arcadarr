"""Several library folders, as the rest of Arcadarr sees them: imports, the
queue, upgrades, the recycle bin, gamelist.xml, RetroCouch, the audit, the
grab sweep and the in-place scan. Made-up ROMs in temporary folders only."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from sqlalchemy import select

from arcadarr import config, runtime_config
from arcadarr.models import Edition, Game, Grab, GrabStatus, LibraryFolder, Platform
from arcadarr.organize import recycle
from arcadarr.services import library_folders as lf


@pytest.fixture(autouse=True)
def _fresh_probes():
    lf.forget_probes()
    yield
    lf.forget_probes()


@pytest.fixture
def second(client, session, tmp_path_factory):
    path = tmp_path_factory.mktemp("roms2")
    f = LibraryFolder(name="Second", path=str(path))
    session.add(f)
    session.commit()
    return f


def _platform(session, slug="nes") -> Platform:
    return session.scalar(select(Platform).where(Platform.slug == slug))


def _game(session, title="Fixture Quest", slug="nes", **kw) -> Game:
    g = Game(title=title, slug=title.lower().replace(" ", "-"), platform_id=_platform(session, slug).id, **kw)
    session.add(g)
    session.commit()
    return g


def _rom(path: Path, data: bytes = b"made-up rom") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


# ---- imports -------------------------------------------------------------------------------


def test_import_goes_to_the_games_folder(client, session, second, isolated_data_dir):
    g = _game(session, library_folder_id=second.id)
    src = _rom(isolated_data_dir / "downloads" / "Fixture Quest (USA).nes")
    r = client.post("/api/import/run", json={"file_paths": [str(src)]})
    assert r.status_code == 200 and r.json()["imported"], r.text
    path = Path(session.scalar(select(Edition.file_path).where(Edition.game_id == g.id)))
    assert Path(second.path) in path.parents
    detail = client.get(f"/api/games/{g.id}").json()
    assert detail["library_folder_id"] == second.id
    assert detail["library_folder"] == {"id": second.id, "name": "Second"}


def test_import_follows_the_systems_folder(client, session, second, isolated_data_dir):
    _platform(session).library_folder_id = second.id
    session.commit()
    g = _game(session)
    src = _rom(isolated_data_dir / "downloads" / "Fixture Quest (USA).nes")
    client.post("/api/import/run", json={"file_paths": [str(src)]})
    path = Path(session.scalar(select(Edition.file_path).where(Edition.game_id == g.id)))
    assert Path(second.path) in path.parents


def test_import_into_an_offline_folder_waits(client, session, second, isolated_data_dir, sample_game):
    # The folder held ROMs and now shows empty: an unmounted share.
    second.last_scan_items = 3
    session.commit()
    g = _game(session, library_folder_id=second.id)
    src = _rom(isolated_data_dir / "downloads" / "Fixture Quest (USA).nes")
    r = client.post("/api/import/run", json={"file_paths": [str(src)]})
    assert r.status_code == 409 and "can't be reached" in r.json()["detail"]
    assert session.scalar(select(Edition).where(Edition.game_id == g.id)) is None
    assert not any(Path(second.path).iterdir())  # nothing written there or anywhere


def test_queue_watcher_retries_an_offline_folder(session, second, isolated_data_dir, monkeypatch):
    from arcadarr import download
    from arcadarr.download.base import DownloadJob
    from arcadarr.services import queue_watcher

    second.last_scan_items = 3
    session.commit()
    g = _game(session, library_folder_id=second.id)
    content = _rom(isolated_data_dir / "downloads" / "Fixture Quest (USA).nes")
    session.add(
        Grab(
            game_id=g.id,
            indexer_name="x",
            release_title="Fixture Quest",
            release_url="magnet:?xt=urn:btih:abc",
            info_hash="abc",
            status=GrabStatus.DOWNLOADING,
        )
    )
    session.commit()

    class Client:
        def list(self):
            return [
                DownloadJob(
                    info_hash="abc",
                    name="Fixture Quest",
                    save_path=str(content.parent),
                    content_path=str(content),
                    progress=1.0,
                    state="uploading",
                    size_bytes=content.stat().st_size,
                )
            ]

    monkeypatch.setattr(download, "get_active_client", lambda: Client())
    queue_watcher.run_queue_watcher()
    session.expire_all()
    grab = session.scalar(select(Grab).where(Grab.game_id == g.id))
    assert grab.status == GrabStatus.DOWNLOADING  # waits; tried again next time
    assert session.scalar(select(Edition).where(Edition.game_id == g.id)) is None


def test_create_game_checks_the_folder(client, session, second):
    r = client.post("/api/games", json={"title": "New One", "platform_slug": "nes", "library_folder_id": 999})
    assert r.status_code == 400
    second.read_only = True
    session.commit()
    r = client.post(
        "/api/games", json={"title": "New One", "platform_slug": "nes", "library_folder_id": second.id}
    )
    assert r.status_code == 400 and "read-only" in r.json()["detail"]
    second.read_only = False
    session.commit()
    r = client.post(
        "/api/games", json={"title": "New One", "platform_slug": "nes", "library_folder_id": second.id}
    )
    assert r.status_code == 201 and r.json()["library_folder"]["id"] == second.id
    gid = r.json()["id"]
    r = client.patch(f"/api/games/{gid}", json={"library_folder_id": None})
    assert r.status_code == 200 and r.json()["library_folder_id"] is None


# ---- read-only folders ------------------------------------------------------------------


def test_recycle_and_remove_never_touch_a_read_only_folder(session, second, isolated_data_dir):
    second.read_only = True
    session.commit()
    rom = _rom(Path(second.path) / "NES" / "a.nes")
    runtime_config.set_value("library.recycle_bin", str(isolated_data_dir / "bin"))
    with pytest.raises(recycle.ReadOnlyFolder):
        recycle.recycle(rom, "test")
    with pytest.raises(recycle.ReadOnlyFolder):
        recycle.remove(rom, "test")
    assert rom.read_bytes() == b"made-up rom"


def test_recycle_keeps_the_path_inside_its_folder(session, second, isolated_data_dir):
    rom = _rom(Path(second.path) / "NES" / "a.nes")
    runtime_config.set_value("library.recycle_bin", str(isolated_data_dir / "bin"))
    assert recycle.recycle(rom, "test") == "recycled"
    moved = list((isolated_data_dir / "bin").rglob("a.nes"))
    assert len(moved) == 1 and moved[0].parent.name == "NES"


def test_companion_in_a_read_only_folder_stays(client, session, second, sample_game):
    from arcadarr.models import CompanionFile

    second.read_only = True
    f = _rom(Path(second.path) / "manual.pdf", b"%PDF")
    row = CompanionFile(
        game_id=sample_game.id, name="manual.pdf", kind="manual", file_path=str(f), file_size=4
    )
    session.add(row)
    session.commit()
    assert client.delete(f"/api/companions/{row.id}").status_code == 409
    assert f.exists()


# ---- gamelist.xml ------------------------------------------------------------------------


def test_gamelist_written_in_each_writable_folder(session, second, tmp_path_factory):
    from arcadarr.services import gamelist

    p = _platform(session)
    third = LibraryFolder(name="Old", path=str(tmp_path_factory.mktemp("roms3")), read_only=True)
    session.add(third)
    session.commit()
    a = _rom(config.settings.library_dir / p.folder_name / "Alpha.nes")
    b = _rom(Path(second.path) / p.folder_name / "Beta.nes")
    c = _rom(Path(third.path) / p.folder_name / "Gamma.nes")
    for title, path in (("Alpha", a), ("Beta", b), ("Gamma", c)):
        g = _game(session, title)
        session.add(Edition(game_id=g.id, file_path=str(path), file_size=1))
    session.commit()

    result = gamelist.write_platform(session, p)
    assert result["ok"], result
    main_xml = (a.parent / "gamelist.xml").read_text(encoding="utf-8")
    second_xml = (b.parent / "gamelist.xml").read_text(encoding="utf-8")
    assert "Alpha.nes" in main_xml and "Beta.nes" not in main_xml
    assert "Beta.nes" in second_xml and "Alpha.nes" not in second_xml
    assert not (c.parent / "gamelist.xml").exists()  # read-only: never written


# ---- RetroCouch ----------------------------------------------------------------------------


@pytest.fixture
def couch_key(client, monkeypatch):
    monkeypatch.setenv("ARCADARR_DISABLE_RATE_LIMIT", "1")
    from arcadarr.services import api_keys

    client.headers["X-Api-Key"] = api_keys.create_key("couch-test")["key"]


def test_couch_serves_a_rom_from_another_folder(client, couch_key, session, second):
    g = _game(session)
    rom = _rom(Path(second.path) / "NES" / "Fixture Quest.nes", b"NES-ROM")
    session.add(Edition(game_id=g.id, file_path=str(rom), file_size=7))
    session.commit()
    r = client.get(f"/api/couch/games/{g.id}/rom")
    assert r.status_code == 200 and r.content == b"NES-ROM"


def test_couch_says_offline_not_missing(client, couch_key, session, second):
    g = _game(session)
    second.last_scan_items = 1
    session.add(Edition(game_id=g.id, file_path=str(Path(second.path) / "NES" / "gone.nes"), file_size=7))
    session.commit()
    r = client.get(f"/api/couch/games/{g.id}/rom")
    assert r.status_code == 503 and "can't be reached" in r.json()["detail"]


# ---- audit, health and the grab sweep ---------------------------------------------------


def test_audit_never_reports_an_offline_folders_games_missing(session, second):
    from arcadarr.services import library_audit

    g = _game(session)
    second.last_scan_items = 1
    session.add(Edition(game_id=g.id, file_path=str(Path(second.path) / "NES" / "a.nes"), file_size=1))
    session.commit()
    out = library_audit.run_library_audit()
    assert out["missing"] == 0 and out["skipped_folder_offline"] == 1
    fixed = library_audit.auto_fix(dry_run=False)
    assert fixed["deleted_orphans"] == 0
    assert session.scalar(select(Edition).where(Edition.game_id == g.id)) is not None


def test_health_warns_about_an_offline_folder(session, second):
    from arcadarr.services import health_checks

    second.last_scan_items = 1
    session.commit()
    checks = {c["id"]: c for c in health_checks.run(live=False)}
    c = checks[f"library_folder_{second.id}"]
    assert c["status"] == "warn" and "Second" in c["name"]


def test_grab_sweep_starts_nothing_for_an_offline_folder(session, second):
    from arcadarr.services import grab_sweep

    second.last_scan_items = 1
    session.commit()
    aimed = _game(session, "Aimed There", library_folder_id=second.id)
    elsewhere = _game(session, "Goes To Main")
    picked = {g.id for g in grab_sweep._eligible_games(session, cap=10)}
    assert elsewhere.id in picked and aimed.id not in picked


# ---- scan in place ------------------------------------------------------------------------


def test_scan_a_folder_in_place(client, session, second, monkeypatch):
    from arcadarr.services import library_scan

    root = Path(second.path)
    rom = _rom(root / "nes" / "Scanned Game (USA).nes")
    fresh = _rom(root / "nes" / "Still Copying (USA).nes")
    old = time.time() - 3600
    os.utime(rom, (old, old))
    monkeypatch.setattr(library_scan, "STILL_COPYING_SECONDS", 300)
    target = _rom(root.parent / f"{root.name}-elsewhere" / "Linked (USA).nes")
    try:
        (root / "nes" / "Linked (USA).nes").symlink_to(target)
        linked = True
    except OSError:  # Windows without the right to make links
        linked = False

    r = client.post(f"/api/library-folders/{second.id}/scan", json={})
    assert r.status_code == 202, r.text
    library_scan.wait(30)
    state = library_scan.state()
    assert state["added"] == 1 and state["still_copying"] == 1
    if linked:
        assert state["links_skipped"] == 1
    session.expire_all()
    titles = set(session.scalars(select(Game.title)))
    assert "Scanned Game" in titles and "Still Copying" not in titles
    assert session.get(LibraryFolder, second.id).last_scan_items >= 1
    assert rom.exists() and fresh.exists()  # nothing moved


def test_scan_takes_a_second_look_at_sizes(client, session, second, monkeypatch):
    """A copy tool that sets an old date from the start still shows a growing size."""
    from arcadarr.services import library_scan

    root = Path(second.path)
    growing = _rom(root / "nes" / "Growing (USA).nes")
    old = time.time() - 3600
    os.utime(growing, (old, old))
    monkeypatch.setattr(library_scan, "SETTLE_SECONDS", 0.01)
    real_sleep = library_scan.time.sleep

    def grow(seconds):
        with growing.open("ab") as f:
            f.write(b"more")
        os.utime(growing, (old, old))
        real_sleep(seconds)

    monkeypatch.setattr(library_scan.time, "sleep", grow)
    assert client.post(f"/api/library-folders/{second.id}/scan", json={}).status_code == 202
    library_scan.wait(30)
    state = library_scan.state()
    assert state["added"] == 0 and state["still_copying"] == 1


def _link_dir(link: Path, target: Path) -> bool:
    try:
        link.symlink_to(target, target_is_directory=True)
        return True
    except OSError:
        return False


def test_a_linked_system_folder_still_scans(client, session, second):
    """People link ROM folders into their library; earlier scans followed
    them, so a system folder that is a link still works."""
    from arcadarr.services import library_scan

    root = Path(second.path)
    elsewhere = root.parent / f"{root.name}-roms" / "nes"
    rom = _rom(elsewhere / "Linked Folder Game (USA).nes")
    old = time.time() - 3600
    os.utime(rom, (old, old))
    if not _link_dir(root / "nes", elsewhere):
        pytest.skip("this machine can't make links")
    assert client.post(f"/api/library-folders/{second.id}/scan", json={}).status_code == 202
    library_scan.wait(30)
    assert library_scan.state()["added"] == 1
    session.expire_all()
    assert "Linked Folder Game" in set(session.scalars(select(Game.title)))


def test_a_game_recorded_through_a_link_is_kept(client, session, second, sample_game):
    """An upgrade: a game an earlier scan recorded through a linked file keeps
    its file, is never called missing, and isn't counted as a skipped link."""
    from arcadarr.services import library_audit, library_scan

    root = Path(second.path)
    target = _rom(root.parent / f"{root.name}-elsewhere" / "Old Link (USA).nes")
    link = root / "nes" / "Old Link (USA).nes"
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("this machine can't make links")
    ed = Edition(game_id=sample_game.id, file_path=str(link), file_size=4)
    session.add(ed)
    session.commit()

    assert client.post(f"/api/library-folders/{second.id}/scan", json={}).status_code == 202
    library_scan.wait(30)
    state = library_scan.state()
    assert state["already_known"] == 1 and state["links_skipped"] == 0
    assert library_audit.run_library_audit()["missing"] == 0
    session.expire_all()
    assert session.get(Edition, ed.id) is not None


def test_a_hung_listing_ends_only_that_scan(client, session, second, monkeypatch):
    from arcadarr.services import library_scan

    root = Path(second.path)
    _rom(root / "nes" / "Hung (USA).nes")
    monkeypatch.setattr(library_scan, "LIST_SECONDS", 0.2)
    real_scandir = library_scan.os.scandir
    release = threading.Event()

    def hang(path):
        if Path(path).name == "nes":
            release.wait(5)
        return real_scandir(path)

    monkeypatch.setattr(library_scan.os, "scandir", hang)
    try:
        assert client.post(f"/api/library-folders/{second.id}/scan", json={}).status_code == 202
        library_scan.wait(10)
        state = library_scan.state()
        assert not state["running"]
        assert "stopped answering" in (state["last_error"] or "")
    finally:
        release.set()
        library_scan._stuck_lists.clear()


def test_scan_refuses_an_offline_folder(client, session, second):
    second.last_scan_items = 5
    session.commit()
    assert client.post(f"/api/library-folders/{second.id}/scan", json={}).status_code == 409


# ---- companion files and the recycle bin ---------------------------------------------------


def _companion(session, game_id, path):
    from arcadarr.models import CompanionFile

    row = CompanionFile(game_id=game_id, name=path.name, kind="other", file_path=str(path), file_size=1)
    session.add(row)
    session.commit()
    return row


def test_removed_companion_goes_to_the_bin_alone(client, session, sample_game, isolated_data_dir):
    folder = config.settings.library_dir / "PS1" / "Fixture Quest"
    disc1 = _rom(folder / "Fixture Quest (Disc 1).chd")
    disc2 = _rom(folder / "Fixture Quest (Disc 2).chd")
    m3u = folder / "Fixture Quest.m3u"
    m3u.write_text(f"{disc1.name}\n{disc2.name}\n", encoding="utf-8")
    runtime_config.set_value("library.recycle_bin", str(isolated_data_dir / "bin"))
    row = _companion(session, sample_game.id, m3u)

    assert client.delete(f"/api/companions/{row.id}").status_code == 204
    assert not m3u.exists()
    assert disc1.exists() and disc2.exists()  # the discs it lists stay
    assert [p.name for p in (isolated_data_dir / "bin").rglob("*") if p.is_file() and p.suffix == ".m3u"] == [
        "Fixture Quest.m3u"
    ]


def test_removed_companion_without_a_bin_is_deleted_alone(client, session, sample_game):
    folder = config.settings.library_dir / "PS1" / "Other"
    disc = _rom(folder / "Other (Disc 1).chd")
    cue = folder / "Other.cue"
    cue.write_text(f'FILE "{disc.name}" BINARY\n', encoding="utf-8")
    row = _companion(session, sample_game.id, cue)
    assert client.delete(f"/api/companions/{row.id}").status_code == 204
    assert not cue.exists() and disc.exists()


# ---- an empty folder that had games ------------------------------------------------------


def test_an_empty_folder_says_why_and_can_be_marked_empty(client, session, second):
    second.last_scan_items = 1200
    session.commit()
    lf.forget_probes()
    row = next(f for f in client.get("/api/library-folders").json()["folders"] if f["id"] == second.id)
    assert row["online"] is False
    assert row["offline_reason"] == "empty" and row["known_items"] == 1200

    r = client.post(f"/api/library-folders/{second.id}/empty")
    assert r.status_code == 200, r.text
    assert r.json()["online"] is True and r.json()["offline_reason"] is None
    # Only for a folder that's offline for being empty.
    assert client.post(f"/api/library-folders/{second.id}/empty").status_code == 409


def test_a_scan_that_finds_files_undoes_really_empty(client, session, second):
    from arcadarr.services import library_scan

    second.empty_confirmed = True
    session.commit()
    rom = _rom(Path(second.path) / "nes" / "Back Again (USA).nes")
    old = time.time() - 3600
    os.utime(rom, (old, old))
    assert client.post(f"/api/library-folders/{second.id}/scan", json={}).status_code == 202
    library_scan.wait(30)
    session.expire_all()
    f = session.get(LibraryFolder, second.id)
    assert f.empty_confirmed is None and f.last_scan_items == 1


def test_an_unreachable_folder_says_so(client, session, second):
    second.path = str(Path(second.path) / "gone")
    session.commit()
    lf.forget_probes()
    row = next(f for f in client.get("/api/library-folders").json()["folders"] if f["id"] == second.id)
    # Nothing recorded there yet, but it isn't there at all: "checking" at
    # first (a drive may be waking), offline once that has lasted.
    assert row["offline_reason"] == "checking" and row["online"] is False
    lf._trouble_since[lf._norm(Path(second.path))] -= lf.OFFLINE_AFTER
    lf._recent.clear()
    row = next(f for f in client.get("/api/library-folders").json()["folders"] if f["id"] == second.id)
    assert row["offline_reason"] == "unreachable"


# ---- sleeping drives -------------------------------------------------------------------


def test_a_drive_that_takes_10_seconds_to_wake_is_never_offline(client, session, second, monkeypatch):
    """The first listing takes 10 s: the page shows "checking" after 3 s,
    nothing is warned about, and once the drive answers it's online."""
    from arcadarr.services import health_checks

    real = lf._lists_something
    woke = threading.Event()

    def sleepy(root):
        if not woke.is_set():
            time.sleep(10)
            woke.set()
        return real(root)

    sleepy.__name__ = "_lists_something"
    monkeypatch.setattr(lf, "_lists_something", sleepy)
    _rom(Path(second.path) / "nes" / "Sleepy (USA).nes")
    second.last_scan_items = 1
    session.commit()
    lf.forget_probes()

    started = time.monotonic()
    state = lf.state(session)
    assert time.monotonic() - started < 5  # the page waits 3 s, not 10
    assert second.id in state.offline_ids and second.id in state.checking_ids
    assert not [c for c in health_checks._library_folders() if c["id"] == f"library_folder_{second.id}"]

    assert woke.wait(15)
    time.sleep(0.1)
    assert lf.offline_reason(second, session) is None  # the slow answer counts


def test_couch_tries_the_file_before_saying_offline(client, couch_key, session, second, monkeypatch):
    """A folder that's slow to list doesn't stop RetroCouch: the file is opened directly."""
    g = _game(session)
    rom = _rom(Path(second.path) / "NES" / "Awake.nes", b"NES-ROM")
    session.add(Edition(game_id=g.id, file_path=str(rom), file_size=7))
    session.commit()
    monkeypatch.setattr(lf, "offline_reason", lambda f, s=None: "hung")
    r = client.get(f"/api/couch/games/{g.id}/rom")
    assert r.status_code == 200 and r.content == b"NES-ROM"


def test_couch_plays_a_game_recorded_through_a_link(client, couch_key, session, second):
    g = _game(session)
    target = _rom(Path(second.path).parent / f"{Path(second.path).name}-outside" / "Linked.nes", b"LINKED")
    link = Path(second.path) / "NES" / "Linked.nes"
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("this machine can't make links")
    session.add(Edition(game_id=g.id, file_path=str(link), file_size=6))
    session.commit()
    r = client.get(f"/api/couch/games/{g.id}/rom")
    assert r.status_code == 200 and r.content == b"LINKED"


# ---- a folder Arcadarr can't write to -------------------------------------------------


def test_a_folder_arcadarr_cant_write_to_says_so(client, session, second, monkeypatch):
    from arcadarr.services import health_checks

    writable = lf._writable

    def no_write(root):
        return False if lf._norm(root) == lf._norm(Path(second.path)) else writable(root)

    no_write.__name__ = "_writable"
    monkeypatch.setattr(lf, "_writable", no_write)
    lf.forget_probes()
    row = next(f for f in client.get("/api/library-folders").json()["folders"] if f["id"] == second.id)
    assert row["writable"] is False
    runtime_config.set_value(lf.DEFAULT_KEY, str(second.id))
    g = _game(session)
    assert lf.target_for(session, g).id == lf.MAIN_ID  # not offered for imports
    checks = {c["id"]: c for c in health_checks._library_folders()}
    assert "can't write" in checks[f"library_folder_{second.id}_read_only"]["message"]


# ---- can't write, while filing or reading in place ----------------------------------------


def _cant_write(monkeypatch, *paths):
    real = lf._writable
    blocked = {lf._norm(Path(p)) for p in paths}

    def fake(root):
        return False if lf._norm(root) in blocked else real(root)

    fake.__name__ = "_writable"
    monkeypatch.setattr(lf, "_writable", fake)
    lf.forget_probes()


def test_no_cant_write_warning_for_an_in_place_library(client, session, second, monkeypatch):
    from arcadarr.services import health_checks, library_dir

    _cant_write(monkeypatch, second.path, config.settings.library_dir)
    monkeypatch.setattr(library_dir, "organizes", lambda: False)
    ids = {c["id"] for c in health_checks._library_folders()}
    assert f"library_folder_{second.id}_read_only" not in ids
    assert "library_folder_1_read_only" not in ids
    assert client.get("/api/library-folders").json()["organize"] is False


def test_folder_1_cant_write_is_the_library_check_not_a_folder_warning(session, monkeypatch):
    from arcadarr.services import health_checks, library_dir

    _cant_write(monkeypatch, config.settings.library_dir)
    monkeypatch.setattr(library_dir, "organizes", lambda: True)
    assert "library_folder_1_read_only" not in {c["id"] for c in health_checks._library_folders()}
    monkeypatch.setattr(library_dir, "status", lambda: {"path": "/lib", "exists": True, "writable": False})
    msg = library_dir.health()["message"]
    assert "Mount it read-write" in msg and "File imports" in msg and "read-only in Settings" not in msg


def test_import_waits_when_folder_1_cant_be_written(
    client, session, isolated_data_dir, sample_game, monkeypatch
):
    from arcadarr.services import library_dir

    _cant_write(monkeypatch, config.settings.library_dir)
    monkeypatch.setattr(library_dir, "organizes", lambda: True)
    g = _game(session)
    src = _rom(isolated_data_dir / "downloads" / "Fixture Quest (USA).nes")
    r = client.post("/api/import/run", json={"file_paths": [str(src)]})
    assert r.status_code == 409 and "can't write" in r.json()["detail"]
    assert session.scalar(select(Edition).where(Edition.game_id == g.id)) is None
    assert src.exists()
