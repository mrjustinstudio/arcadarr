"""Multi-disc games: one game per ES-DE ".m3u" folder, and a disc count."""

from __future__ import annotations

from sqlalchemy import insert, select

from arcadarr import runtime_config
from arcadarr.models import Artwork, Collection, Edition, Game, Platform, collection_game
from arcadarr.services import library_scan, multi_disc


def test_folder_helpers():
    assert multi_disc.folder_of("/lib/c64/0 Grad Nord (8873).m3u/0GRADNO1.D64") == (
        "/lib/c64/0 Grad Nord (8873).m3u",
        "0 Grad Nord (8873).m3u",
    )
    assert multi_disc.folder_of("C:\\lib\\amiga\\Game.M3U\\Game_Disk1.adf") == (
        "C:\\lib\\amiga\\Game.M3U",
        "Game.M3U",
    )
    assert multi_disc.folder_of("/lib/psx/Game (USA).m3u") is None  # the playlist itself
    assert multi_disc.folder_of("/lib/psx/Game (USA) (Disc 1).chd") is None
    assert multi_disc.folder_title("0 Grad Nord (8873).m3u") == "0 Grad Nord"
    assert multi_disc.folder_title("Alone in the Dark - The New Nightmare (USA).m3u") == (
        "Alone in the Dark - The New Nightmare"
    )


def test_count_discs():
    f = "/lib/c64/Game (1).m3u/"
    assert multi_disc.count_discs([f + "A0.D64", f + "A1.D64", f + "A2.D64", f + "Game (1).m3u"]) == 3
    # Two files of one disc (a .cue and its .bin) count once by their markers.
    p = "/lib/psx/X.m3u/"
    assert multi_disc.count_discs([p + "X (Disc 1).cue", p + "X (Disc 1).bin", p + "X (Disc 2).cue"]) == 2
    assert multi_disc.count_discs(["/lib/psx/FF7 (USA) (Disc 1).chd", "/lib/psx/FF7 (USA) (Disc 3).chd"]) == 2
    assert multi_disc.count_discs(["/lib/amiga/Game_Disk1.adf", "/lib/amiga/Game_Disk2.adf"]) == 2
    # Disc 1 often has no marker at all.
    a8 = ["/lib/atari800/Taam.atr", "/lib/atari800/Taam - Disk 2.atr", "/lib/atari800/Taam - Disk 3.atr"]
    assert multi_disc.count_discs(a8) == 3
    assert (
        multi_disc.count_discs(
            ["/lib/amiga/G.m3u/G.adf", "/lib/amiga/G.m3u/G_Disk2.adf", "/lib/amiga/G.m3u/G_Disk3.adf"]
        )
        == 3
    )
    # Two tape sides plus the same game as one .tap: still two.
    zx = ["/lib/zx/Olympics (Side A).tzx", "/lib/zx/Olympics (Side B).tzx", "/lib/zx/Olympics.tap"]
    assert multi_disc.count_discs(zx) == 2
    assert multi_disc.count_discs(["/lib/gb/Tetris (World).gb"]) is None
    assert multi_disc.count_discs(["/lib/gb/Tetris (World).gb", "/lib/gb/Tetris (Japan).gb"]) is None
    assert multi_disc.count_discs([f + "only.d64"]) is None
    assert multi_disc.count_discs([]) is None


def _platform(session, slug="c64"):
    return session.scalars(select(Platform).where(Platform.slug == slug)).one()


def test_old_disc_games_fold_into_one_game_per_folder(client, session):
    c64 = _platform(session)
    folder = "/lib/c64/0 Grad Nord (8873).m3u"
    discs = []
    for n in range(5):
        g = Game(title=f"0GRADNO{n}", slug=f"0gradno{n}", platform_id=c64.id, monitored=False)
        session.add(g)
        session.flush()
        session.add(Edition(game_id=g.id, file_path=f"{folder}/0GRADNO{n}.D64", file_size=1))
        discs.append(g)
    discs[2].local_cover_path = "/media/c64/covers/0 Grad Nord (8873).png"
    discs[3].monitored = True
    # A game with one disc in the folder and a file elsewhere stays.
    other = Game(title="Loose", slug="loose", platform_id=c64.id, monitored=False)
    session.add(other)
    session.flush()
    session.add(Edition(game_id=other.id, file_path="/lib/c64/Loose.d64", file_size=1))
    session.add(Edition(game_id=other.id, file_path=f"{folder}/EXTRA.D64", file_size=1))
    coll = Collection(slug="favs", name="Favs")
    session.add(coll)
    session.flush()
    session.execute(insert(collection_game).values(collection_id=coll.id, game_id=discs[4].id))
    session.add(Artwork(game_id=discs[1].id, kind="screenshot", file_path="/data/shot.png"))
    # A single-disc game elsewhere is left alone.
    solo = Game(title="Solo", slug="solo", platform_id=c64.id, monitored=False)
    session.add(solo)
    session.flush()
    session.add(Edition(game_id=solo.id, file_path="/lib/c64/Solo.d64", file_size=1))
    session.commit()
    keep_id = discs[2].id

    out = multi_disc.refresh()
    assert out["folders"] == 1 and out["renamed"] == 1 and out["deleted"] == 4 and out["created"] == 0
    assert out["moved"] == 5  # four discs plus EXTRA from "Loose"

    session.expire_all()
    games = {g.title: g for g in session.scalars(select(Game).where(Game.platform_id == c64.id))}
    assert set(games) == {"0 Grad Nord", "Loose", "Solo"}
    grad = games["0 Grad Nord"]
    assert grad.id == keep_id  # the one with box art
    assert grad.local_cover_path == "/media/c64/covers/0 Grad Nord (8873).png"
    assert grad.monitored is True
    assert grad.disc_count == 6
    assert len(grad.editions) == 6
    assert session.scalars(select(collection_game.c.game_id)).all() == [grad.id]
    assert session.scalars(select(Artwork.game_id)).all() == [grad.id]
    assert games["Loose"].disc_count is None and len(games["Loose"].editions) == 1
    assert games["Solo"].disc_count is None

    # Running again changes nothing.
    again = multi_disc.refresh()
    assert again == {"folders": 0, "moved": 0, "renamed": 0, "created": 0, "deleted": 0, "recounted": 0}


def test_a_loosely_matching_old_name_takes_the_folder_name(client, session):
    c64 = _platform(session)
    folder = "/lib/c64/Berania (9106).m3u"
    for letter in "ABC":
        g = Game(
            title=f"BERANI-{letter}", slug=f"berani-{letter.lower()}", platform_id=c64.id, monitored=False
        )
        session.add(g)
        session.flush()
        session.add(Edition(game_id=g.id, file_path=f"{folder}/BERANI-{letter}.D64", file_size=1))
    session.commit()

    multi_disc.refresh()
    session.expire_all()
    [game] = session.scalars(select(Game).where(Game.platform_id == c64.id)).all()
    assert game.title == "Berania" and game.disc_count == 3
    assert multi_disc.refresh()["renamed"] == 0


def test_folder_discs_join_a_game_that_already_has_the_folder_name(client, session):
    ps1 = _platform(session, "ps1")
    folder = "/lib/psx/All Star Action (Europe).m3u"
    named = Game(title="All Star Action", slug="all-star-action", platform_id=ps1.id, monitored=False)
    stray = Game(title="ASA DISC2", slug="asa-disc2", platform_id=ps1.id, monitored=False)
    session.add_all([named, stray])
    session.flush()
    session.add(
        Edition(game_id=named.id, file_path=f"{folder}/All Star Action (Europe) (Disc 1).chd", file_size=1)
    )
    session.add(Edition(game_id=stray.id, file_path=f"{folder}/ASA DISC2.chd", file_size=1))
    stray.cover_url = "https://images.example/asa.jpg"
    session.commit()

    out = multi_disc.refresh()
    assert out["folders"] == 1 and out["deleted"] == 1 and out["renamed"] == 0

    session.expire_all()
    [game] = session.scalars(select(Game).where(Game.platform_id == ps1.id)).all()
    assert game.id == named.id
    assert game.cover_url == "https://images.example/asa.jpg"  # carried over, it had none
    assert game.disc_count == 2


def test_scan_makes_one_game_of_a_m3u_folder(isolated_data_dir, client, session):
    roms = isolated_data_dir / "library" / "ROMs"
    folder = roms / "c64" / "0 Grad Nord (8873).m3u"
    folder.mkdir(parents=True)
    for n in range(3):
        (folder / f"0GRADNO{n}.D64").write_bytes(b"disk%d" % n)
    (folder / "0 Grad Nord (8873).m3u").write_text("0GRADNO0.D64\n")
    (roms / "c64" / "Solo.d64").write_bytes(b"solo")
    runtime_config.set_value("library.root", str(roms))
    before = {p: p.read_bytes() for p in roms.rglob("*") if p.is_file()}

    result = library_scan.run(roms)
    assert result["added"] == 4
    assert result["games_created"] == 2

    games = {g.title: g for g in session.scalars(select(Game)).all()}
    assert set(games) == {"0 Grad Nord", "Solo"}
    assert games["0 Grad Nord"].disc_count == 3
    assert len(games["0 Grad Nord"].editions) == 3
    assert games["Solo"].disc_count is None
    # Nothing in the library was touched.
    assert {p: p.read_bytes() for p in roms.rglob("*") if p.is_file()} == before

    # The Games list shows the count and can show only multi-disc games.
    rows = client.get("/api/games", params={"multi_disc": "true"}).json()
    assert [(r["title"], r["disc_count"]) for r in rows] == [("0 Grad Nord", 3)]
    rows = client.get("/api/games", params={"multi_disc": "false"}).json()
    assert [r["title"] for r in rows] == ["Solo"]
    detail = client.get(f"/api/games/{games['0 Grad Nord'].id}").json()
    assert detail["disc_count"] == 3
