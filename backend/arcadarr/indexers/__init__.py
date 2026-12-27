"""Indexer integrations.

Newznab/Torznab ROM categories used by Prowlarr:

- 4320 Games/Other (generic fallback)
- 4340 Games/Handheld
- 4380 Games/ROM
- 4400 Games/MAME
- 4450 Games/PS1 (and other console-specific where available)
"""

from __future__ import annotations

ROM_CATEGORIES: dict[str, list[int]] = {
    "default": [4320, 4380],
    "handheld": [4340, 4380, 4320],
    "arcade": [4400, 4320],
    "ps1": [4450, 4380, 4320],
}

# Platform slug → category set. Slugs not listed fall back to "default".
PLATFORM_CATEGORIES: dict[str, str] = {
    "gb": "handheld",
    "gbc": "handheld",
    "gba": "handheld",
    "nds": "handheld",
    "psp": "handheld",
    "ps1": "ps1",
    "arcade": "arcade",
}


def categories_for(platform_slug: str | None) -> list[int]:
    if not platform_slug:
        return list(ROM_CATEGORIES["default"])
    key = PLATFORM_CATEGORIES.get(platform_slug, "default")
    return list(ROM_CATEGORIES[key])
