"""Metadata providers and search-chain orchestration.

The chain runs each configured provider in priority order, merges the
results by case-folded title + platform, and returns a ranked list.
ScreenScraper is promoted to first when the search is platform-specific
to arcade or MAME.
"""

from __future__ import annotations

from difflib import SequenceMatcher

from .base import GameCandidate, MetadataProvider
from .igdb import IGDBProvider
from .mobygames import MobyGamesProvider
from .screenscraper import ScreenScraperProvider
from .thegamesdb import TheGamesDBProvider

PROVIDER_CLASSES: list[type] = [
    IGDBProvider,
    TheGamesDBProvider,
    MobyGamesProvider,
    ScreenScraperProvider,
]

ARCADE_PLATFORMS = {"arcade", "mame"}


def get_provider(name: str):
    for cls in PROVIDER_CLASSES:
        if getattr(cls, "name", None) == name:
            return cls.from_config()
    return None


def configured_providers() -> list[MetadataProvider]:
    out: list[MetadataProvider] = []
    for cls in PROVIDER_CLASSES:
        try:
            inst = cls.from_config()
        except NotImplementedError:
            inst = None
        if inst is not None:
            out.append(inst)
    return out


def search_metadata(
    query: str,
    platform_slug: str | None = None,
    *,
    providers: list[MetadataProvider] | None = None,
) -> list[GameCandidate]:
    """Run query through each configured provider, merge by title +
    platform, score by title similarity, and return best-first."""
    if not query or not query.strip():
        return []

    chain = providers if providers is not None else configured_providers()
    if platform_slug in ARCADE_PLATFORMS:
        chain = sorted(chain, key=lambda p: 0 if p.name == "screenscraper" else 1)

    seen: dict[tuple[str, str | None], GameCandidate] = {}
    for provider in chain:
        try:
            candidates = provider.search(query, platform_slug)
        except Exception:
            # A failing provider must not break the chain.
            continue
        for c in candidates:
            key = (c.title.casefold(), c.platform_slug)
            score = _similarity(query, c.title)
            if key not in seen or score > seen[key].score:
                c.score = score
                seen[key] = c
            else:
                # Carry the higher score across duplicate provider hits.
                seen[key].score = max(seen[key].score, score)

    ranked = sorted(seen.values(), key=lambda c: c.score, reverse=True)
    return ranked


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.casefold(), b.casefold()).ratio()


__all__ = [
    "GameCandidate",
    "MetadataProvider",
    "PROVIDER_CLASSES",
    "configured_providers",
    "get_provider",
    "search_metadata",
]
