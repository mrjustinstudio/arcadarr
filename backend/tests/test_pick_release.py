"""pick_release — pure unit tests covering filter + score + ranking."""

from __future__ import annotations

from dataclasses import dataclass

from arcadarr.indexers.prowlarr import Release
from arcadarr.services.grab_sweep import (
    pick_release,
    score_release,
)


@dataclass
class Profile:
    region_order: list[str]
    min_size_bytes: int | None = None
    max_size_bytes: int | None = None
    require_verified: bool = False
    cutoff: int = 0
    reject_regex: list[str] | None = None
    prefer_regex: list[str] | None = None

    def __post_init__(self):
        self.reject_regex = self.reject_regex or []
        self.prefer_regex = self.prefer_regex or []


def _release(title: str, **kwargs) -> Release:
    return Release(
        indexer=kwargs.pop("indexer", "test"),
        title=title,
        download_url="magnet:test",
        info_hash=kwargs.pop("info_hash", None),
        size_bytes=kwargs.pop("size_bytes", 4 * 1024 * 1024),
        seeders=kwargs.pop("seeders", 5),
        publish_date=None,
        categories=[],
    )


# ---------- region scoring ----------


def test_first_region_in_order_wins():
    profile = Profile(region_order=["USA", "Europe", "Japan"])
    usa = _release("Super Mario 64 (USA)")
    eur = _release("Super Mario 64 (Europe)")
    jpn = _release("Super Mario 64 (Japan)")
    assert score_release(usa, profile) > score_release(eur, profile)
    assert score_release(eur, profile) > score_release(jpn, profile)


def test_swapped_region_order_swaps_winner():
    p_usa = Profile(region_order=["USA", "Europe", "Japan"])
    p_jpn = Profile(region_order=["Japan", "USA", "Europe"])
    usa = _release("Game (USA)")
    jpn = _release("Game (Japan)")
    assert pick_release([usa, jpn], p_usa).title == "Game (USA)"
    assert pick_release([usa, jpn], p_jpn).title == "Game (Japan)"


def test_unknown_region_still_eligible_with_low_cutoff():
    profile = Profile(region_order=["USA"], cutoff=0)
    r = _release("Game (Foreign Lands)")
    assert pick_release([r], profile) is r


def test_unknown_region_filtered_by_high_cutoff():
    profile = Profile(region_order=["USA"], cutoff=80)
    r = _release("Game (Foreign Lands)")
    assert pick_release([r], profile) is None


# ---------- bad-dump rejection ----------


def test_bad_dump_marker_always_rejected():
    profile = Profile(region_order=["USA"])
    assert score_release(_release("Game (USA) [b]"), profile) == -1
    assert score_release(_release("Game (USA) (Bad Dump)"), profile) == -1
    assert score_release(_release("Game (USA) [b1]"), profile) == -1


def test_bad_dump_loses_to_clean_release():
    profile = Profile(region_order=["USA"])
    bad = _release("Game (USA) [b]")
    good = _release("Game (USA)")
    assert pick_release([bad, good], profile) is good


# ---------- size guards ----------


def test_min_size_filter():
    profile = Profile(region_order=["USA"], min_size_bytes=1_000_000)
    small = _release("Tiny (USA)", size_bytes=500_000)
    big = _release("Big (USA)", size_bytes=2_000_000)
    assert score_release(small, profile) == -1
    assert score_release(big, profile) > 0


def test_max_size_filter():
    profile = Profile(region_order=["USA"], max_size_bytes=1_000_000)
    small = _release("Small (USA)", size_bytes=500_000)
    big = _release("Big (USA)", size_bytes=2_000_000)
    assert score_release(small, profile) > 0
    assert score_release(big, profile) == -1


# ---------- regex filters ----------


def test_reject_regex_filters_out():
    profile = Profile(region_order=["USA"], reject_regex=[r"\(Beta\)"])
    beta = _release("Game (USA) (Beta)")
    final = _release("Game (USA)")
    assert pick_release([beta, final], profile) is final


def test_prefer_regex_boosts_score():
    profile = Profile(region_order=["USA"], prefer_regex=[r"\(Rev A\)"])
    plain = _release("Game (USA)")
    revised = _release("Game (USA) (Rev A)")
    assert score_release(revised, profile) > score_release(plain, profile)


def test_invalid_regex_does_not_crash():
    profile = Profile(region_order=["USA"], reject_regex=["[unclosed"])
    r = _release("Game (USA)")
    assert score_release(r, profile) > 0


# ---------- require_verified ----------


def test_require_verified_filters_unverified_titles():
    profile = Profile(region_order=["USA"], require_verified=True)
    unmarked = _release("Game (USA)")
    nointro = _release("Game (USA) (No-Intro)")
    redump = _release("Game (USA) (Redump)")
    assert score_release(unmarked, profile) == -1
    assert score_release(nointro, profile) > 0
    assert score_release(redump, profile) > 0


def test_verified_hint_bonus_when_not_required():
    profile = Profile(region_order=["USA"])
    plain = _release("Game (USA)")
    nointro = _release("Game (USA) (No-Intro)")
    assert score_release(nointro, profile) > score_release(plain, profile)


# ---------- penalties ----------


def test_default_negative_terms_penalize():
    profile = Profile(region_order=["USA"])
    final = _release("Game (USA)")
    proto = _release("Game (USA) Proto")
    assert score_release(proto, profile) < score_release(final, profile)


def test_zero_seeders_penalty():
    profile = Profile(region_order=["USA"])
    seeded = _release("Game (USA)", seeders=10)
    dead = _release("Game (USA)", seeders=0)
    assert score_release(seeded, profile) > score_release(dead, profile)


def test_high_seeders_bonus():
    profile = Profile(region_order=["USA"])
    low = _release("Game (USA)", seeders=2)
    high = _release("Game (USA)", seeders=50)
    assert score_release(high, profile) > score_release(low, profile)


# ---------- pick_release ----------


def test_pick_release_returns_none_when_empty():
    assert pick_release([], Profile(region_order=["USA"])) is None


def test_pick_release_returns_none_when_all_filtered():
    profile = Profile(region_order=["USA"], min_size_bytes=10_000_000)
    rs = [_release("a", size_bytes=1), _release("b", size_bytes=2)]
    assert pick_release(rs, profile) is None


def test_pick_release_returns_highest():
    profile = Profile(region_order=["USA"])
    a = _release("Game (USA)", seeders=1)
    b = _release("Game (USA) (No-Intro)", seeders=50)
    c = _release("Game (Europe)", seeders=20)
    assert pick_release([a, b, c], profile) is b


def test_cutoff_blocks_low_scores():
    """A release that *technically* matches but doesn't clear the
    cutoff is rejected — the upgrade gate."""
    profile = Profile(region_order=["USA"], cutoff=200)
    r = _release("Game (USA)")
    assert pick_release([r], profile) is None
