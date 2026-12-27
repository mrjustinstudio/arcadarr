"""Per-system completeness: regions and kinds from dat names, owned/wanted/
missing, and adding missing games as wanted."""

from __future__ import annotations

import pytest

from arcadarr import verification
from arcadarr.services.dat_catalog import normalize, parse_title

GAMES = [
    # (name, sha1, category)
    ("Super Mario 64 (USA)", "a" * 40, None),
    ("Super Mario 64 (Japan)", "b" * 40, None),
    ("Super Mario 64 (USA) (Rev 1)", "c" * 40, None),
    ("Legend of Zelda, The - Ocarina of Time (USA)", "d" * 40, None),
    ("Sin and Punishment (Japan)", "e" * 40, None),
    ("Densha de Go! 64 (Japan)", "f" * 40, None),
    ("Wave Race 64 (Korea)", "1" * 40, None),
    ("Mario Kart 64 (World)", "2" * 40, None),
    ("Starfox 64 (USA) (Beta)", "3" * 40, None),
    ("Doom 64 (USA) (Demo)", "4" * 40, None),
    ("Bomberman 64 (USA) (Unl)", "5" * 40, None),
    ("[BIOS] 64DD IPL (Japan)", "6" * 40, None),
]


def _dat_xml() -> str:
    games = "\n".join(
        f'<game name="{n}">{f"<category>{c}</category>" if c else ""}'
        f'<rom name="{n}.z64" size="1" crc="{s[:8]}" sha1="{s}"/></game>'
        for n, s, c in GAMES
    )
    return (
        '<?xml version="1.0"?><datafile><header><name>Nintendo - Nintendo 64 (BigEndian)</name>'
        f"<homepage>https://www.no-intro.org</homepage></header>{games}</datafile>"
    )


@pytest.fixture
def n64_dat(isolated_data_dir, client):
    dats = isolated_data_dir / "dats"
    dats.mkdir(exist_ok=True)
    (dats / "n64.dat").write_text(_dat_xml(), encoding="utf-8")
    verification.clear_cache()
    client.post("/api/system/dats/refresh")
    yield
    verification.clear_cache()


@pytest.mark.parametrize(
    "name, base, regions, kinds",
    [
        ("Super Mario 64 (USA)", "Super Mario 64", ("USA",), set()),
        ("Mario Kart 64 (USA, Europe) (Rev 1)", "Mario Kart 64", ("USA", "Europe"), set()),
        ("Wave Race 64 (Korea)", "Wave Race 64", ("Korea",), set()),
        ("Starfox 64 (Japan) (Beta 2)", "Starfox 64", ("Japan",), {"beta"}),
        ("Doom (USA) (Proto)", "Doom", ("USA",), {"beta"}),
        ("Game (Europe) (Demo) (Kiosk)", "Game", ("Europe",), {"demo"}),
        ("Tengen Tetris (USA) (Unl)", "Tengen Tetris", ("USA",), {"unlicensed"}),
        ("[BIOS] 64DD IPL (Japan)", "64DD IPL", ("Japan",), {"bios"}),
        ("Hong Kong 97 (Hong Kong)", "Hong Kong 97", ("Hong Kong",), set()),
        ("No Region Game", "No Region Game", ("Unknown",), set()),
    ],
)
def test_parse_title(name, base, regions, kinds):
    info = parse_title(name)
    assert info.base == base
    assert info.regions == regions
    assert set(info.kinds) == kinds


def test_redump_categories():
    assert parse_title("Some Disc (USA)", "Applications").kinds == {"other"}
    assert parse_title("Some Disc (USA)", "Demos").kinds == {"demo"}
    assert parse_title("Some Disc (USA)", "Games").kinds == frozenset()


def test_normalize_matches_dat_and_library_titles():
    assert normalize("Legend of Zelda, The - Ocarina of Time") == normalize(
        "The Legend of Zelda: Ocarina of Time"
    )
    assert normalize("Banjo & Kazooie") == normalize("Banjo and Kazooie")


def test_completeness_every_region_by_default(client, n64_dat):
    body = client.get("/api/platforms/n64/completeness").json()
    assert body["dats"] == ["Nintendo - Nintendo 64 (BigEndian)"]
    titles = [i["title"] for i in body["items"]]
    # Plain licensed games only; Rev 1 / Japan Mario 64 fold into one game.
    assert titles == [
        "Densha de Go! 64",
        "Legend of Zelda, The - Ocarina of Time",
        "Mario Kart 64",
        "Sin and Punishment",
        "Super Mario 64",
        "Wave Race 64",
    ]
    assert body["missing"] == 6 and body["owned"] == 0
    regions = {r["region"]: r["total"] for r in body["regions"]}
    assert regions["Korea"] == 1 and regions["Japan"] == 3 and regions["USA"] == 2
    kinds = {k["kind"]: k["total"] for k in body["kinds"]}
    assert kinds["beta"] == 1 and kinds["demo"] == 1 and kinds["unlicensed"] == 1 and kinds["bios"] == 1


def test_region_filter_any_region_with_world(client, n64_dat):
    body = client.get("/api/platforms/n64/completeness", params={"regions": "Japan,Korea"}).json()
    assert [i["title"] for i in body["items"]] == [
        "Densha de Go! 64",
        "Mario Kart 64",  # World counts for every region
        "Sin and Punishment",
        "Super Mario 64",
        "Wave Race 64",
    ]
    mario = next(i for i in body["items"] if i["title"] == "Super Mario 64")
    assert mario["regions"] == ["Japan"]
    assert mario["names"] == ["Super Mario 64 (Japan)"]

    no_world = client.get(
        "/api/platforms/n64/completeness", params={"regions": "Korea", "world_counts": "false"}
    ).json()
    assert [i["title"] for i in no_world["items"]] == ["Wave Race 64"]


def test_kinds_are_opt_in(client, n64_dat):
    body = client.get(
        "/api/platforms/n64/completeness", params={"include": "beta,demo,unlicensed,bios", "regions": "USA"}
    ).json()
    titles = {i["title"] for i in body["items"]}
    assert {"Starfox 64", "Doom 64", "Bomberman 64"} <= titles
    assert "64DD IPL" not in titles  # Japan only


def test_owned_by_hash_or_title_and_wanted(client, n64_dat, isolated_data_dir):
    from arcadarr.db import SessionLocal
    from arcadarr.models import Edition

    sm = client.post("/api/games", json={"title": "Super Mario 64", "platform_slug": "n64"}).json()
    client.post("/api/games", json={"title": "The Legend of Zelda: Ocarina of Time", "platform_slug": "n64"})
    other = client.post("/api/games", json={"title": "Some Other Name", "platform_slug": "n64"}).json()
    with SessionLocal() as s:
        # Owned through its hash even though the library title differs.
        s.add(Edition(game_id=other["id"], file_path="/x/wr.z64", verification_hash="1" * 40))
        s.add(Edition(game_id=sm["id"], file_path="/x/sm.z64"))
        s.commit()
    items = {i["title"]: i for i in client.get("/api/platforms/n64/completeness").json()["items"]}
    assert items["Super Mario 64"]["status"] == "owned"
    assert items["Wave Race 64"]["status"] == "owned"
    assert items["Wave Race 64"]["game_id"] == other["id"]
    assert items["Legend of Zelda, The - Ocarina of Time"]["status"] == "wanted"
    assert items["Sin and Punishment"]["status"] == "missing"


def test_want_adds_missing_titles_once(client, n64_dat):
    r = client.post(
        "/api/platforms/n64/completeness/want",
        json={"titles": ["Sin and Punishment", "Densha de Go! 64", "Not In The Dat", "Sin and Punishment"]},
    )
    assert r.json()["added"] == 2
    again = client.post("/api/platforms/n64/completeness/want", json={"titles": ["Sin and Punishment"]})
    assert again.json()["added"] == 0
    items = {i["title"]: i for i in client.get("/api/platforms/n64/completeness").json()["items"]}
    assert items["Sin and Punishment"]["status"] == "wanted"
    game = client.get(f"/api/games/{items['Sin and Punishment']['game_id']}").json()
    assert game["monitored"] is True
    assert game["status"] == "wanted"


def test_system_without_a_dat(client):
    body = client.get("/api/platforms/snes/completeness").json()
    assert body["dats"] == [] and body["items"] == []
    assert client.get("/api/platforms/nope/completeness").status_code == 404


def test_dats_found_by_no_intro_and_redump_names(client, isolated_data_dir):
    """Systems whose dat is named differently from our folder name
    ("Commodore - 64" vs No-Intro's "Commodore - Commodore 64", Redump's
    "Sega - Mega CD & Sega CD") still get their list."""
    dats = isolated_data_dir / "dats"
    dats.mkdir(exist_ok=True)
    for fname, header, game in [
        ("c64.dat", "Commodore - Commodore 64 (Tapes)", "Bruce Lee (USA)"),
        ("mcd.dat", "Sega - Mega CD &amp; Sega CD", "Sonic CD (USA)"),
        ("ngpc.dat", "SNK - NeoGeo Pocket Color", "Card Fighters' Clash (USA)"),
    ]:
        (dats / fname).write_text(
            f'<?xml version="1.0"?><datafile><header><name>{header}</name></header>'
            f'<game name="{game}"><rom name="{game}.bin" size="1" crc="12345678" '
            f'sha1="{fname[0] * 40}"/></game></datafile>',
            encoding="utf-8",
        )
    verification.clear_cache()
    client.post("/api/system/dats/refresh")
    try:
        for slug, title in [("c64", "Bruce Lee"), ("megacd", "Sonic CD"), ("ngpc", "Card Fighters' Clash")]:
            body = client.get(f"/api/platforms/{slug}/completeness").json()
            assert [i["title"] for i in body["items"]] == [title], slug
        # The plain Neo Geo Pocket must not pick up the Color list.
        assert client.get("/api/platforms/ngp/completeness").json()["items"] == []
    finally:
        verification.clear_cache()
