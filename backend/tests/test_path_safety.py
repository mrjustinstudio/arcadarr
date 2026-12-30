"""Files stay inside their folders: names made of dots, blackhole names,
links in a download, archive entries, and changes sent from another site.
Each of these failed on 0.11.0."""

from __future__ import annotations

import os
import time
import zipfile
from pathlib import Path

import pytest

from arcadarr.config import settings
from arcadarr.organize import archives
from arcadarr.organize.rename import render_path
from arcadarr.services import import_pipeline

# ---- names made only of dots ------------------------------------------------


@pytest.mark.parametrize(
    "template,tokens",
    [
        (
            "{publisher}/{developer}/{title}{ext}",
            {"title": "Game", "publisher": "..", "developer": "..", "ext": ".sfc"},
        ),
        ("{platform_folder}/{title}/{title}{ext}", {"platform_folder": "snes", "title": "..", "ext": ".sfc"}),
        ("{platform_folder}/{title}{ext}", {"platform_folder": "../../etc", "title": "x", "ext": ".sfc"}),
        ("{title}/{title}/{title}{ext}", {"title": ".", "ext": ".sfc"}),
    ],
)
def test_dots_only_names_stay_in_the_library(tmp_path, template, tokens):
    rel = render_path(template, tokens)
    assert ".." not in rel.parts and "." not in rel.parts
    library = (tmp_path / "library").resolve()
    assert library in (library / rel).resolve().parents


def test_control_characters_are_dropped():
    rel = render_path("{title}{ext}", {"title": "Bad\x07Name\x7f", "ext": ".sfc"})
    assert str(rel) == "BadName.sfc"


def test_a_destination_outside_the_library_is_refused(tmp_path, monkeypatch):
    src = tmp_path / "download" / "game.sfc"
    src.parent.mkdir()
    src.write_bytes(b"rom")
    from arcadarr.services import library_dir, library_folders

    library = tmp_path / "library"
    library.mkdir(exist_ok=True)
    monkeypatch.setattr(library_dir, "organizes", lambda: True)
    monkeypatch.setattr(library_folders, "target_for", lambda s, g: object())
    monkeypatch.setattr(library_folders, "path_of", lambda f: library)
    monkeypatch.setattr(library_folders, "online", lambda f, s=None: True)
    monkeypatch.setattr(library_folders, "writable", lambda f: True)
    monkeypatch.setattr(import_pipeline, "tokens_for", lambda **_: {})
    monkeypatch.setattr(import_pipeline, "render_path", lambda *a, **k: Path("..") / "outside.sfc")
    with pytest.raises(import_pipeline.OutsideLibrary):
        import_pipeline._organise(None, src, game=None, platform=None, edition=None)
    assert not (tmp_path / "outside.sfc").exists()


# ---- blackhole ------------------------------------------------------------------


def _blackhole(tmp_path):
    from arcadarr.download.blackhole import TorrentBlackholeClient

    watch, done = tmp_path / "watch", tmp_path / "done"
    watch.mkdir()
    done.mkdir()
    return TorrentBlackholeClient(str(watch), str(done)), done


@pytest.mark.parametrize("name", ["../outside", "..", ".", "a/../../outside"])
def test_a_blackhole_name_never_points_outside_completed(tmp_path, name):
    b, _ = _blackhole(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    f = outside / "secret.sfc"
    f.write_bytes(b"x")
    old = time.time() - 3600
    os.utime(f, (old, old))
    os.utime(outside, (old, old))
    b._remember("j1", name, b.watch / "x.torrent")
    jobs = b.list()
    assert jobs[0].content_path is None and jobs[0].state == "queued"
    b.remove("j1", delete_files=True)
    assert f.exists() and (tmp_path / "done").exists()


def test_a_blackhole_never_removes_a_second_library_folder(tmp_path, session):
    from arcadarr.models import LibraryFolder

    b, done = _blackhole(tmp_path)
    second = done / "second"
    (second / "snes").mkdir(parents=True)
    (second / "snes" / "game.sfc").write_bytes(b"rom")
    session.add(LibraryFolder(name="Second", path=str(second)))
    session.commit()
    b._remember("j1", "second", b.watch / "x.torrent")
    b.remove("j1", delete_files=True)
    assert (second / "snes" / "game.sfc").exists()


def test_a_blackhole_never_removes_the_library(tmp_path, monkeypatch):
    b, done = _blackhole(tmp_path)
    library = done / "library"
    (library / "snes").mkdir(parents=True)
    (library / "snes" / "game.sfc").write_bytes(b"rom")
    monkeypatch.setattr(settings, "library_dir", library)
    b._remember("j1", "library", b.watch / "x.torrent")
    b.remove("j1", delete_files=True)
    assert (library / "snes" / "game.sfc").exists()


# ---- links in a download -----------------------------------------------------------


def test_links_in_a_download_are_skipped(tmp_path, session, sample_platform):
    outside = tmp_path / "outside" / "private.sfc"
    outside.parent.mkdir()
    outside.write_bytes(b"x" * 4096)
    download = tmp_path / "download"
    download.mkdir()
    (download / "real.sfc").write_bytes(b"rom")
    try:
        os.symlink(outside, download / "big.sfc")
        os.symlink(outside.parent, download / "folder", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this machine can't make links")
    picked = import_pipeline._pick_rom_file(download, session)
    assert picked == download / "real.sfc"


# ---- archive entries -------------------------------------------------------------------


def test_a_zip_entry_into_a_neighbour_folder_is_refused(tmp_path):
    # ".extracted-a" and ".extracted-ab": a plain prefix check let this through.
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../.extracted-ab/evil.sfc", b"x")
    target = tmp_path / ".extracted-a"
    result = archives.extract(archive, target)
    assert result.ok is False and "unsafe" in (result.error or "")
    assert not (tmp_path / ".extracted-ab").exists()


def test_a_zip_entry_naming_the_folder_itself_is_refused(tmp_path):
    archive = tmp_path / "b.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("x/../../b-out.sfc", b"x")
    result = archives.extract(archive, tmp_path / "out")
    assert result.ok is False
    assert not (tmp_path / "b-out.sfc").exists()


# ---- changes sent from another site ------------------------------------------------------


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_a_change_from_another_site_is_refused(client, site):
    r = client.put("/api/settings", json={}, headers={"Sec-Fetch-Site": site})
    assert r.status_code == 403
    assert "another site" in r.json()["detail"]


@pytest.mark.parametrize(
    "headers",
    [
        {},  # an app or a script (RetroCouch, API key): no Sec-Fetch-Site
        {"Sec-Fetch-Site": "same-origin"},  # Arcadarr's own pages
        {"Sec-Fetch-Site": "none"},  # typed into the address bar
        {"Sec-Fetch-Site": "same-site", "X-Requested-With": "arcadarr"},
    ],
)
def test_changes_from_arcadarr_and_apps_still_work(client, headers):
    r = client.put("/api/settings", json={}, headers=headers)
    assert r.status_code != 403


def test_reading_from_another_site_isnt_blocked_here(client):
    assert client.get("/api/system/health", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200


# ---- dat files ------------------------------------------------------------------


@pytest.mark.parametrize("name", ["../outside.dat", "..\\outside.dat", "a/../../outside.dat"])
def test_an_uploaded_dat_stays_in_the_dats_folder(client, isolated_data_dir, name):
    """The name an upload carries was used as a path."""
    r = client.post("/api/system/dats/upload", files={"file": (name, b"<datafile></datafile>", "text/xml")})
    assert r.status_code == 200
    assert not (settings.dats_dir.parent / "outside.dat").exists()
    assert (settings.dats_dir / "outside.dat").exists()
