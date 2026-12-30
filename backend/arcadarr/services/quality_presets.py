"""Trash Guides-style quality profile presets.

Static, well-documented templates the operator can apply with one
click. Each preset returns a dict that maps directly onto the fields
of the ``QualityProfile`` model.
"""

from __future__ import annotations

from ..words import keep

PRESETS: list[dict] = [
    {
        "id": "usa-verified",
        "name": keep("USA verified-only"),
        "summary": keep(
            "USA region preference, only No-Intro / Redump verified ROMs are "
            "acceptable, beta/proto/demo are rejected outright."
        ),
        "profile": {
            "name": "USA verified-only",
            "categories": ["home_console", "handheld", "arcade", "pc", "computer"],
            "region_order": ["USA", "Europe", "World", "Japan"],
            "require_verified": True,
            "cutoff": 50,
            "reject_regex": [r"\(Beta\)", r"\(Proto\)", r"\(Demo\)", r"\(Sample\)"],
            "prefer_regex": [r"\(No-Intro\)", r"\(Redump\)", r"\(Rev [A-Z0-9]+\)"],
        },
    },
    {
        "id": "japan-verified",
        "name": keep("Japan verified-only"),
        "summary": keep(
            "Japan region preference for collectors who want JP originals. "
            "Same verified-only stance as the USA preset."
        ),
        "profile": {
            "name": "Japan verified-only",
            "categories": ["home_console", "handheld", "arcade"],
            "region_order": ["Japan", "USA", "Europe", "World"],
            "require_verified": True,
            "cutoff": 50,
            "reject_regex": [r"\(Beta\)", r"\(Proto\)", r"\(Demo\)"],
            "prefer_regex": [r"\(No-Intro\)", r"\(Redump\)"],
        },
    },
    {
        "id": "europe-pal",
        "name": keep("Europe PAL preference"),
        "summary": keep("Europe region first, USA fallback, no Japan unless nothing else."),
        "profile": {
            "name": "Europe PAL preference",
            "categories": ["home_console", "handheld"],
            "region_order": ["Europe", "USA", "World", "Japan"],
            "require_verified": False,
            "cutoff": 30,
            "reject_regex": [r"\(Beta\)", r"\(Proto\)"],
            "prefer_regex": [r"\(Europe\)", r"\(PAL\)"],
        },
    },
    {
        "id": "any-clean",
        "name": keep("Any region, clean dump"),
        "summary": keep(
            "No region preference — whatever lands first as long as it's not "
            "a known bad dump or beta/proto. Best for filling gaps quickly."
        ),
        "profile": {
            "name": "Any region, clean",
            "categories": ["home_console", "handheld", "arcade", "pc", "computer", "other"],
            "region_order": ["USA", "Europe", "Japan", "World"],
            "require_verified": False,
            "cutoff": 0,
            "reject_regex": [r"\(Beta\)", r"\(Proto\)", r"\(Demo\)", r"\(Sample\)"],
            "prefer_regex": [r"\(No-Intro\)", r"\(Redump\)"],
        },
    },
    {
        "id": "smallest-size",
        "name": keep("Smallest acceptable size"),
        "summary": keep(
            "Discourages re-released editions that bundle DLC / extras. "
            "Sets a max size cap based on platform conventions; combine "
            "with require_verified for strictest pick."
        ),
        "profile": {
            "name": "Smallest size",
            "categories": ["home_console", "handheld"],
            "region_order": ["USA", "Europe", "Japan", "World"],
            "require_verified": False,
            "cutoff": 20,
            "max_size_bytes": 750 * 1024 * 1024,  # 750MB
            "reject_regex": [r"\(Deluxe\)", r"\(Complete Edition\)", r"\+DLC"],
            "prefer_regex": [r"\(No-Intro\)"],
        },
    },
]


def find(preset_id: str) -> dict | None:
    for p in PRESETS:
        if p["id"] == preset_id:
            return p
    return None
