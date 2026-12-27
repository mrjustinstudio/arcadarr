"""TheGamesDB / MobyGames / ScreenScraper provider tests.

HTTP layer is monkeypatched. We exercise from_config gating, search +
fetch normalization, platform-id mapping, and connection-test branches.
"""

from __future__ import annotations

import pytest

from arcadarr import runtime_config
from arcadarr.metadata.igdb import IGDB_PLATFORMS, IGDBProvider
from arcadarr.metadata.mobygames import MobyGamesProvider
from arcadarr.metadata.screenscraper import ScreenScraperProvider
from arcadarr.metadata.thegamesdb import TheGamesDBProvider
from arcadarr.organize.platforms import PLATFORMS


# ---------- TheGamesDB ----------


def test_tgdb_from_config_requires_key():
    assert TheGamesDBProvider.from_config() is None
    runtime_config.set_value("metadata.thegamesdb.api_key", "k")
    assert TheGamesDBProvider.from_config() is not None


def test_tgdb_search_normalizes(monkeypatch):
    runtime_config.set_value("metadata.thegamesdb.api_key", "k")
    p = TheGamesDBProvider.from_config()

    def fake_get(self, path, params=None):
        return {
            "data": {
                "games": [
                    {"id": 100, "game_title": "Mario", "platform": 7, "overview": "x"},
                    {"id": 200, "game_title": "Other", "platform": 6},
                ]
            },
            "include": {
                "boxart": {
                    "data": {
                        "100": [{"side": "front", "filename": "100.jpg"}],
                    }
                }
            },
        }

    monkeypatch.setattr(TheGamesDBProvider, "_get", fake_get)
    results = p.search("mario")
    assert len(results) == 2
    assert results[0].title == "Mario"
    assert results[0].platform_slug == "nes"
    assert "100.jpg" in results[0].cover_url
    assert results[1].platform_slug == "snes"
    assert results[1].cover_url is None


def test_tgdb_fetch_returns_first(monkeypatch):
    runtime_config.set_value("metadata.thegamesdb.api_key", "k")
    p = TheGamesDBProvider.from_config()
    monkeypatch.setattr(
        TheGamesDBProvider,
        "_get",
        lambda self, path, params=None: {
            "data": {"games": [{"id": 42, "game_title": "Fetched", "platform": 6}]},
            "include": {"boxart": {"data": {}}},
        },
    )
    c = p.fetch("42")
    assert c is not None
    assert c.title == "Fetched"


def test_tgdb_fetch_invalid_id():
    runtime_config.set_value("metadata.thegamesdb.api_key", "k")
    p = TheGamesDBProvider.from_config()
    assert p.fetch("not-an-int") is None


def test_tgdb_test_connection_success(monkeypatch):
    runtime_config.set_value("metadata.thegamesdb.api_key", "k")
    p = TheGamesDBProvider.from_config()
    monkeypatch.setattr(TheGamesDBProvider, "_get", lambda self, *a, **kw: {})
    ok, msg = p.test_connection()
    assert ok is True
    assert "TheGamesDB" in msg


def test_tgdb_test_connection_failure(monkeypatch):
    import httpx

    runtime_config.set_value("metadata.thegamesdb.api_key", "k")
    p = TheGamesDBProvider.from_config()

    def boom(self, *a, **kw):
        raise httpx.ConnectError("nope")

    monkeypatch.setattr(TheGamesDBProvider, "_get", boom)
    ok, msg = p.test_connection()
    assert ok is False
    assert "Network" in msg


# ---------- MobyGames ----------


def test_mobygames_from_config_requires_key():
    assert MobyGamesProvider.from_config() is None
    runtime_config.set_value("metadata.mobygames.api_key", "k")
    assert MobyGamesProvider.from_config() is not None


def test_mobygames_search_normalizes(monkeypatch):
    runtime_config.set_value("metadata.mobygames.api_key", "k")
    p = MobyGamesProvider.from_config()

    def fake_get(self, path, params=None):
        return {
            "games": [
                {
                    "game_id": 1,
                    "title": "Chrono Trigger",
                    "description": "RPG",
                    "platforms": [{"platform_id": 15, "platform_name": "SNES"}],
                    "sample_cover": {"image": "https://moby/cover.jpg"},
                }
            ]
        }

    monkeypatch.setattr(MobyGamesProvider, "_get", fake_get)
    results = p.search("chrono")
    assert len(results) == 1
    c = results[0]
    assert c.title == "Chrono Trigger"
    assert c.platform_slug == "snes"
    assert c.cover_url == "https://moby/cover.jpg"


def test_mobygames_fetch_by_id(monkeypatch):
    runtime_config.set_value("metadata.mobygames.api_key", "k")
    p = MobyGamesProvider.from_config()
    monkeypatch.setattr(
        MobyGamesProvider,
        "_get",
        lambda self, path, params=None: {"game_id": 9, "title": "Z", "platforms": []},
    )
    c = p.fetch("9")
    assert c.title == "Z"


def test_mobygames_search_unmapped_platform_yields_none(monkeypatch):
    runtime_config.set_value("metadata.mobygames.api_key", "k")
    p = MobyGamesProvider.from_config()
    monkeypatch.setattr(
        MobyGamesProvider,
        "_get",
        lambda self, *a, **kw: {
            "games": [{"game_id": 1, "title": "X", "platforms": [{"platform_id": 9999}]}]
        },
    )
    results = p.search("x")
    assert results[0].platform_slug is None


# ---------- ScreenScraper ----------


def test_ss_requires_dev_creds():
    assert ScreenScraperProvider.from_config() is None
    runtime_config.set_value("metadata.screenscraper.dev_id", "id")
    assert ScreenScraperProvider.from_config() is None
    runtime_config.set_value("metadata.screenscraper.dev_password", "pw")
    assert ScreenScraperProvider.from_config() is not None


def test_ss_search_picks_english_text(monkeypatch):
    runtime_config.set_value("metadata.screenscraper.dev_id", "id")
    runtime_config.set_value("metadata.screenscraper.dev_password", "pw")
    p = ScreenScraperProvider.from_config()

    def fake_get(self, endpoint, params):
        return {
            "response": {
                "jeux": [
                    {
                        "id": 1,
                        "noms": [
                            {"langue": "fr", "text": "Mario en France"},
                            {"langue": "en", "text": "Mario"},
                        ],
                        "synopsis": [{"langue": "en", "text": "Iconic platformer."}],
                        "systeme": {"id": 4, "text": "SNES"},
                        "medias": [{"type": "box-2D", "url": "https://ss/cover.jpg"}],
                        "editeur": {"text": "Nintendo"},
                        "developpeur": {"text": "Nintendo R&D4"},
                        "dates": [{"region": "us", "text": "1990-08-13"}],
                    }
                ]
            }
        }

    monkeypatch.setattr(ScreenScraperProvider, "_get", fake_get)
    results = p.search("mario")
    assert len(results) == 1
    c = results[0]
    assert c.title == "Mario"
    assert c.platform_slug == "snes"
    assert c.cover_url == "https://ss/cover.jpg"
    assert c.developer == "Nintendo R&D4"
    assert c.publisher == "Nintendo"
    assert c.release_date == "1990-08-13"
    assert "platformer" in c.description.lower()


def test_ss_optional_user_creds_passed(monkeypatch):
    runtime_config.set_value("metadata.screenscraper.dev_id", "id")
    runtime_config.set_value("metadata.screenscraper.dev_password", "pw")
    runtime_config.set_value("metadata.screenscraper.user", "user")
    runtime_config.set_value("metadata.screenscraper.password", "userpw")
    p = ScreenScraperProvider.from_config()

    captured = {}

    def fake_get(self, endpoint, params):
        captured.update(self._params(params))
        return {"response": {"jeux": []}}

    monkeypatch.setattr(ScreenScraperProvider, "_get", fake_get)
    p.search("anything")
    assert captured["ssid"] == "user"
    assert captured["sspassword"] == "userpw"


def test_ss_fetch_returns_none_when_jeu_missing(monkeypatch):
    runtime_config.set_value("metadata.screenscraper.dev_id", "id")
    runtime_config.set_value("metadata.screenscraper.dev_password", "pw")
    p = ScreenScraperProvider.from_config()

    monkeypatch.setattr(ScreenScraperProvider, "_get", lambda self, *a, **kw: {"response": {}})
    assert p.fetch("1") is None


# ---------- chain integration ----------


def test_three_new_providers_show_up_via_chain():
    """All 4 providers configured → all return from configured_providers."""
    runtime_config.set_value("metadata.igdb.client_id", "x")
    runtime_config.set_value("metadata.igdb.client_secret", "y")
    runtime_config.set_value("metadata.thegamesdb.api_key", "k")
    runtime_config.set_value("metadata.mobygames.api_key", "k")
    runtime_config.set_value("metadata.screenscraper.dev_id", "id")
    runtime_config.set_value("metadata.screenscraper.dev_password", "pw")

    from arcadarr import metadata

    names = {p.name for p in metadata.configured_providers()}
    assert names == {"igdb", "thegamesdb", "mobygames", "screenscraper"}


@pytest.mark.parametrize(
    ("ids", "asked", "shown"),
    [
        ([15], None, "c64"),  # these came back with no system at all
        ([65], None, "atari800"),
        ([26], None, "zx"),
        ([75], None, "appleii"),
        ([130], None, "switch"),
        ([99], None, "nes"),  # the Famicom
        ([13, 6], None, "dos"),
        ([6, 48], None, None),  # only systems we don't have
        ([], None, None),
        ([15, 16, 19], None, "snes"),  # still the console it was shown as before
        ([15, 16, 19], "c64", "c64"),  # unless another system was asked for
        ([13], "scummvm", "scummvm"),
        ([19], "c64", "snes"),  # didn't come out there
    ],
)
def test_igdb_shows_a_game_on_the_right_system(monkeypatch, ids, asked, shown):
    row = {"id": 1, "name": "Boulder Dash", "platforms": ids}
    monkeypatch.setattr(IGDBProvider, "_post", lambda self, endpoint, body: [row])
    (found,) = IGDBProvider("x", "y").search("Boulder Dash", asked)
    assert found.platform_slug == shown


def test_every_system_has_an_igdb_number():
    assert {p.slug for p in PLATFORMS} == set(IGDB_PLATFORMS)
