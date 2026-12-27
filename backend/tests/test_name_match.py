"""Which IGDB game is which of ours (services.name_match)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from arcadarr.services import name_match as nm
from arcadarr.services.name_match import Ours

C64 = 15
PSP = 38


def day(year, month=6):
    return int(datetime(year, month, 1, tzinfo=UTC).timestamp()) if year >= 1970 else (year - 1970) * nm.YEAR


def igdb(i, name, *others, cover="auto", here=None, first=None, platform=C64, **more):
    """One game the way IGDB sends it: fields it has nothing for are left out."""
    row = {"id": i, "name": name, **more}
    if others:
        row["alternative_names"] = [{"id": 9000 + i * 10 + n, "name": o} for n, o in enumerate(others)]
    if cover:
        row["cover"] = {"id": 5000 + i, "image_id": f"co{i}" if cover == "auto" else cover}
    if here:
        row["release_dates"] = [{"id": 7000 + i, "date": day(here), "platform": platform}]
    if first or here:
        row["first_release_date"] = day(first or here)
    return row


def found(titles, rows, platform=C64, computer=True):
    """Our title -> (IGDB's id, how), or "unclear"."""
    games = [t if isinstance(t, Ours) else Ours(n, t) for n, t in enumerate(titles, 1)]
    games = [Ours(n, g.title, g.year) for n, g in enumerate(games, 1)]
    out = nm.match(games, rows, [platform], computer=computer)
    return {
        g.title: (out.matches[g.id].row["id"], out.matches[g.id].how)
        if g.id in out.matches
        else ("unclear" if g.id in out.unclear else None)
        for g in games
    }


def test_names_compare_without_case_punctuation_accents_or_articles():
    k = nm.key
    assert k("The Last Ninja") == k("Last Ninja, The") == k("LAST NINJA")
    assert k("Karate Kid - Part II, The") == k("The Karate Kid: Part II")
    assert k("Legend of Zelda, The - A Link to the Past") == k("The Legend of Zelda: A Link to the Past")
    assert k("Spy vs. Spy") == k("Spy vs Spy")
    assert k("Pokémon Sword") == k("Pokemon Sword")
    assert k("Gertrude's Puzzles") == k("Gertrude’s Puzzles") == k("Gertrudes Puzzles")
    assert k("Pac-Man") == k("Pacman")
    assert k("Dungeons & Dragons") == k("Dungeons and Dragons")
    assert k("A.M.C.: Astro Marine Corps") == k("AMC - Astro Marine Corps")  # initials, no article
    assert k("The A-Team") == k("A-Team, The") == k("A-Team")
    assert k("A Bug's Life") == k("Bug's Life, A") == k("Bug's Life")
    assert k("Elite") != k("Elite Dangerous")
    assert k("ゼルダ") == ""  # nothing to compare


def test_main_name_first_then_other_names_then_roman_numbers():
    rows = [
        igdb(1, "The Last Ninja"),
        igdb(2, "Last Ninja 2: Back with a Vengeance", "Last Ninja 2"),
        igdb(3, "Emperor", "Kaiser"),
        igdb(4, "Elite Dangerous"),
        igdb(5, "Kaiser II"),
    ]
    assert found(["Last Ninja, The", "Last Ninja II", "Kaiser", "Elite", "Kaiser 2"], rows) == {
        "Last Ninja, The": (1, nm.SAME),
        "Last Ninja II": (2, nm.OTHER),
        "Kaiser": (3, nm.OTHER),
        "Elite": None,  # close isn't enough
        "Kaiser 2": (5, nm.SAME),
    }


def test_two_games_with_one_name_need_the_year_or_get_no_cover():
    rows = [
        igdb(1, "Turmoil", here=1982),
        igdb(2, "Turmoil", here=1984),
        igdb(3, "Turmoil", here=1984, cover=None),
    ]
    assert found([Ours(0, "Turmoil", 1982)], rows) == {"Turmoil": (1, nm.SAME)}
    assert found(["Turmoil"], rows) == {"Turmoil": "unclear"}
    assert found([Ours(0, "Turmoil", 1984)], rows) == {"Turmoil": "unclear"}


def test_one_name_the_one_far_more_people_rated_or_the_only_official_one():
    def two(a, b):
        return found(["Frogger"], [igdb(1, "Frogger", **a), igdb(2, "Frogger", **b)])["Frogger"]

    assert two({"total_rating_count": 2}, {"total_rating_count": 140}) == (2, nm.MOST_RATED)
    assert two({"total_rating_count": 3}, {}) == (1, nm.MOST_RATED)
    assert two({"total_rating_count": 2}, {}) == "unclear"  # two ratings say nothing
    assert two({"total_rating_count": 9}, {"total_rating_count": 5}) == "unclear"
    assert two({"game_type": 0}, {"game_type": 5}) == (1, nm.OFFICIAL)
    assert two({"game_type": 12, "total_rating_count": 50}, {"game_type": 8}) == (2, nm.OFFICIAL)
    assert two({"game_status": 6}, {"game_status": 0}) == (2, nm.OFFICIAL)
    assert two({"game_type": 5}, {"game_type": 5}) == "unclear"


def test_the_year_goes_before_the_ratings():
    rows = [igdb(1, "Turmoil", here=1982, total_rating_count=90), igdb(2, "Turmoil", here=1984)]
    assert found([Ours(0, "Turmoil", 1984)], rows) == {"Turmoil": (2, nm.SAME)}
    assert found([Ours(0, "Turmoil", 1991)], rows) == {"Turmoil": "unclear"}  # neither of them
    assert found(["Turmoil"], rows) == {"Turmoil": (1, nm.MOST_RATED)}


def test_ratings_dont_choose_between_other_names():
    rows = [igdb(1, "Nebulus", "Tower Toppler", total_rating_count=80), igdb(2, "Castelian", "Tower Toppler")]
    assert found(["Tower Toppler"], rows) == {"Tower Toppler": "unclear"}


CROWD = ["Wizard's Keep", "Wizard Wars", "Boss Man", "Boss Rush", "Final Lap", "Final Blow"]
CROWD += ["World Cup", "Cup Tie", "Davis Cup", "Cup Fever", "Final Run", "Final Days"]
CROWD += ["Last Wizard", "Big Boss", "Wizard War 2"]


@pytest.mark.parametrize(
    ("ours", "theirs", "more"),
    [
        ("Tower Toppler", "Nebulus", {}),  # words no other game has
        ("Overlord", "Supremacy", {}),
        ("Planet of the Wizard Boss", "Adventure A", {}),  # three words are enough
        ("Pirates!", "Sid Meier's Pirates!", {}),  # part of the main name
        ("Boss", "James\u2019s Boss", {}),
        ("World Trophy Wizard", "Rick Davis' World Trophy Wizard", {}),
        ("Boss", "Boss: The Video Game", {}),
        ("Boss", "Nigel Boss II: Boss", {}),
        ("Ultima I", "Ultima", {}),
        ("720", "720 Degrees", {}),
        ("Wizard", "Oldorf's Revenge", {"year": 1983}),  # the file's name says so
    ],
)
def test_another_name_that_says_enough(ours, theirs, more):
    rows = [igdb(1, theirs, ours, here=1983), *(igdb(i, n) for i, n in enumerate(CROWD, 10))]
    assert found([Ours(0, ours, **more)], rows) == {ours: (1, nm.OTHER)}


@pytest.mark.parametrize(
    ("ours", "theirs"),
    [
        ("Wizard", "Oldorf's Revenge"),
        ("Boss", "Soccer Boss"),
        ("Cup Final", "International Soccer"),
        ("Jax", "Ajax"),  # too short
        ("F1", "Nigel Mansell's World Championship"),
        ("2001", "Sentinel"),
    ],
)
def test_a_short_or_common_other_name_is_not_enough(ours, theirs):
    rows = [igdb(1, theirs, ours, here=1983), *(igdb(i, n) for i, n in enumerate(CROWD, 10))]
    games = [Ours(1, ours), Ours(2, theirs), Ours(3, ours, 1991)]
    out = nm.match(games, rows, [C64], computer=True)
    assert set(out.matches) == {2}  # its own name still counts
    assert {i: r["id"] for i, r in out.vague.items()} == {1: 1, 3: 1}


def test_a_port_or_edition_of_the_same_game_is_not_a_second_game():
    rows = [
        igdb(10, "Prince of Persia", cover=None),
        igdb(11, "Prince of Persia", parent_game=10),
        igdb(12, "Prince of Persia", version_parent=10, cover=None),
    ]
    out = nm.match([Ours(1, "Prince of Persia")], rows, [C64])
    assert out.matches[1].row["id"] == 10
    assert out.matches[1].image == "co11"  # the port's cover, when the game itself has none


def test_a_game_igdb_has_no_cover_for_never_borrows_another():
    rows = [igdb(1, "Boulder Dash", cover=None), igdb(2, "Boulder Dash: The Big One")]
    out = nm.match([Ours(1, "Boulder Dash")], rows, [C64], computer=True)
    assert out.matches[1].image is None


@pytest.mark.parametrize(
    ("ours", "theirs", "computer"),
    [
        ("007 - Agent Under Fire", "James Bond 007: Agent Under Fire", False),
        ("Arch Rivals", "Arch Rivals: A Basketbrawl!", True),
        ("Baseball Stars - Pocket Sports Series", "Baseball Stars", False),
        ("Magical Chase", "Quest: Magical Chase", True),
        ("Centipede", "Retro Arcade: Centipede", False),
        ("Taiho Shichau zo - You're Under Arrest", "You're Under Arrest", False),
    ],
)
def test_a_longer_or_shorter_form_of_the_name_is_similar(ours, theirs, computer):
    assert found([ours], [igdb(1, theirs)], computer=computer) == {ours: (1, nm.NEAR)}


@pytest.mark.parametrize(
    ("ours", "theirs", "computer"),
    [
        ("Soccer", "Super Cup: Soccer", True),  # one everyday word, on a computer
        ("Golf", "Nick Faldo: Golf", False),  # short and everyday anywhere
        ("Boulder Dash - Part 3", "Boulder Dash", True),  # another number, another game
        ("Boulder Dash - Construction Kit", "Boulder Dash", True),
        ("Great Giana", "Great Giana: The Collection", True),
        ("Fun Dash 12", "Fun Dash 11", True),
        ("Winter Games", "Winter Games 2: More Winter", True),
        ("Battle Ship Deluxe", "Battle Ship", True),  # no subtitle to leave out
        ("Lode Runner - Bob's Levels", "Lode Runner", True),  # home-made, on a computer
        ("Columbus - The Egg", "The Egg", False),  # too short to be sure
    ],
)
def test_what_isnt_similar_enough_gets_no_cover(ours, theirs, computer):
    assert found([ours], [igdb(1, theirs)], computer=computer) == {ours: None}


def test_a_similar_name_must_lead_to_one_game_nobody_else_here_has():
    two = [igdb(1, "Star Quest: Dawn"), igdb(2, "Star Quest: Dusk")]
    assert found(["Star Quest"], two) == {"Star Quest": None}
    # Ours already has Boulder Dash itself, so this is another game.
    one = [igdb(1, "Boulder Dash")]
    assert found(["Boulder Dash", "Boulder Dash - Arno's Revenge"], one) == {
        "Boulder Dash": (1, nm.SAME),
        "Boulder Dash - Arno's Revenge": None,
    }
    # Two of ours that both look like it: neither gets it.
    assert found(["Boulder Dash - Arno", "Boulder Dash - Berta"], one) == {
        "Boulder Dash - Arno": None,
        "Boulder Dash - Berta": None,
    }


def test_a_similar_name_must_fit_the_year_in_the_files_name():
    rows = [igdb(1, "Time Warrior: The Saga", here=1987)]
    assert found([Ours(0, "Time Warrior", 1988)], rows) == {"Time Warrior": (1, nm.NEAR)}
    assert found([Ours(0, "Time Warrior", 1993)], rows) == {"Time Warrior": None}


def test_an_old_game_sold_again_on_a_newer_system_isnt_its_sequel():
    system = [igdb(i, f"Launch Game {i}x", here=2005, platform=PSP) for i in range(100, 110)]
    crash = igdb(1, "Crash Bandicoot", here=2007, first=1996, platform=PSP)
    burnout = igdb(2, "Burnout Legends", here=2005, platform=PSP)
    titles = ["Crash Bandicoot - Gatchanko World", "Burnout Legends - Platinum Race"]
    assert found(titles, [*system, crash, burnout], PSP, computer=False) == {
        "Crash Bandicoot - Gatchanko World": None,
        "Burnout Legends - Platinum Race": (2, nm.NEAR),
    }


def test_two_names_in_one_title_and_packs_of_two():
    rows = [igdb(1, "Neo Turf Masters"), igdb(2, "Rogue Spear"), igdb(3, "Short Order")]
    titles = ["Big Tournament Golf ~ Neo Turf Masters", "Short Order + Eggsplode!"]
    assert found(titles, rows, computer=False) == {
        "Big Tournament Golf ~ Neo Turf Masters": (1, nm.SAME),
        "Short Order + Eggsplode!": (3, nm.NEAR),
    }


def test_the_year_comes_from_the_files_name():
    assert nm.file_year(["Turmoil (1984)(Bug-Byte Software).tzx"]) == 1984
    assert nm.file_year(["Game (1984).tap", "Game (1984)[a].tap"]) == 1984
    assert nm.file_year(["Game (1984).tap", "Game (1986).tap"]) is None
    assert nm.file_year(["Hardy (19xx)(X).tzx", "Last Ninja II (4285).d64", ""]) is None


def test_odd_answers_dont_stop_it():
    rows = [
        {"id": 1},
        {"name": "No id"},
        {"id": 2, "name": None, "cover": 5},
        igdb(3, "Elite", cover="../evil"),
    ]
    rows.append(
        {"id": 4, "name": "Old", "release_dates": [{"id": 1, "platform": C64}, 7], "first_release_date": -9e9}
    )
    out = nm.match([Ours(1, "Elite"), Ours(2, "Old", 1985), Ours(3, "")], rows, [C64])
    assert out.matches[1].image is None
    assert out.matches[2].row["id"] == 4
    assert 3 not in out.matches
