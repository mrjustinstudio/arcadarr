"""``MetadataProvider`` Protocol + shared types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class GameCandidate:
    provider: str
    provider_id: str
    title: str
    platform_slug: str | None = None
    cover_url: str | None = None
    description: str | None = None
    developer: str | None = None
    publisher: str | None = None
    release_date: str | None = None
    score: float = 0.0
    raw: dict = field(default_factory=dict)


@runtime_checkable
class MetadataProvider(Protocol):
    name: str

    @classmethod
    def from_config(cls) -> MetadataProvider | None:
        """Return a configured instance, or ``None`` when keys are missing."""
        ...

    def search(self, query: str, platform_slug: str | None = None) -> list[GameCandidate]:
        """Return candidates ranked by best-match-first."""
        ...

    def fetch(self, provider_id: str) -> GameCandidate | None:
        """Return a single candidate by its provider-specific id, or None."""
        ...

    def test_connection(self) -> tuple[bool, str]:
        """Return ``(ok, human_message)``."""
        ...
