"""Pydantic response/request schemas shared across API routers.

Schemas are kept in one place so the same shape is reused for list /
detail / search responses. ``model_config = ConfigDict(from_attributes=True)``
lets each schema be built straight from a SQLAlchemy ORM instance.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..models import EditionSource, GameStatus, GrabStatus, VerificationStatus


class _ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True, use_enum_values=True)


class PlatformOut(_ORMBase):
    id: int
    slug: str
    name: str
    short_name: str | None = None
    manufacturer: str | None = None
    year_released: int | None = None
    rom_extensions: list[str] = Field(default_factory=list)
    folder_name: str
    region_priority: list[str] = Field(default_factory=list)
    enabled: bool = True
    launch_command: str | None = None
    # The library folder this system's new files go to (None: the default).
    library_folder_id: int | None = None


class PlatformWithCount(PlatformOut):
    game_count: int = 0


class EditionOut(_ORMBase):
    id: int
    game_id: int
    release_id: int | None = None
    file_path: str
    file_size: int
    region: str
    revision: str | None = None
    language_code: str | None = None
    verification_status: VerificationStatus
    verification_hash: str | None = None
    quality_score: int
    source: EditionSource
    added_at: datetime


class GrabOut(_ORMBase):
    id: int
    game_id: int
    indexer_name: str
    release_title: str
    release_url: str
    info_hash: str | None = None
    size_bytes: int
    seeders: int | None = None
    region: str | None = None
    revision: str | None = None
    status: GrabStatus
    failure_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class GameOut(_ORMBase):
    id: int
    title: str
    slug: str
    platform_id: int
    cover_url: str | None = None
    # True when /api/games/{id}/cover has a picture: a provider's cover or
    # one from ES-DE's media folder.
    has_cover: bool = False
    # True when the game has no cover but /api/games/{id}/screenshot has a
    # title screen or screenshot from ES-DE's media folder. Not box art.
    has_screenshot: bool = False
    # How many discs the game has; None for a single-disc game.
    disc_count: int | None = None
    description: str | None = None
    developer: str | None = None
    publisher: str | None = None
    release_date: date | None = None
    genres: list[str] = Field(default_factory=list)
    rating: float | None = None
    monitored: bool
    status: GameStatus
    field_locks: list[str] = Field(default_factory=list)
    added_at: datetime
    last_refreshed_at: datetime | None = None

    igdb_id: int | None = None
    thegamesdb_id: int | None = None
    mobygames_id: int | None = None
    screenscraper_id: int | None = None
    retroachievements_id: int | None = None
    # The game's own library folder choice (None: its system's, then the
    # default folder). See GET /api/library-folders.
    library_folder_id: int | None = None


class LibraryFolderRef(BaseModel):
    id: int
    name: str


class GameDetail(GameOut):
    platform: PlatformOut
    editions: list[EditionOut] = Field(default_factory=list)
    grabs: list[GrabOut] = Field(default_factory=list)
    # The library folder new files of this game go to.
    library_folder: LibraryFolderRef | None = None


class GameCreate(BaseModel):
    """Add a new game to the library, either by metadata candidate or
    by raw fields. ``provider``+``provider_id`` is the canonical path —
    metadata gets re-fetched from the provider; ``title``+``platform_slug``
    is the manual fallback for when metadata is unreachable."""

    title: str | None = Field(default=None, max_length=255)  # models.MAX_TITLE
    platform_slug: str | None = None
    provider: str | None = None
    provider_id: str | None = None
    monitored: bool = True
    # Optional: the library folder this game's files go to (its own choice).
    library_folder_id: int | None = None


def refuse_null(cls, value):
    """For a PATCH field the database can't keep empty: leaving it out keeps
    it as it is, and null is a 422, not a database error (a 500)."""
    if value is None:
        raise ValueError("can't be null; leave it out to keep it as it is")
    return value


# Lengths match the database columns: PostgreSQL refuses longer text (a 500).
class GamePatch(BaseModel):
    monitored: bool | None = None
    field_locks: list[str] | None = None
    title: str | None = Field(default=None, max_length=255)
    publisher: str | None = Field(default=None, max_length=255)
    developer: str | None = Field(default=None, max_length=255)
    cover_url: str | None = Field(default=None, max_length=512)
    description: str | None = Field(default=None, max_length=100_000)
    retroachievements_id: int | None = None
    # null clears the game's own choice (it follows its system again).
    library_folder_id: int | None = None

    _not_null = field_validator("monitored", "title")(refuse_null)


class GameCandidateOut(BaseModel):
    """A metadata search result, normalized across providers."""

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
    # The library's copy of this game on this platform, when there is one
    # (filled by /api/search and /api/metadata/lookup; null elsewhere).
    game_id: int | None = None
    game_status: GameStatus | None = None
    game_monitored: bool | None = None


class SearchResults(BaseModel):
    library: list[GameOut] = Field(default_factory=list)
    candidates: list[GameCandidateOut] = Field(default_factory=list)


class SettingsOut(BaseModel):
    """Flat key/value bag — values come from runtime_config (Setting table
    first, env-fallback second). Secret keys are returned as the literal
    string ``"***"`` if a value is set, ``null`` otherwise."""

    values: dict[str, Any]
    # Keys an environment variable controls (key -> variable name). The
    # value shown is the variable's, and PUT refuses to change them.
    env_controlled: dict[str, str] = {}


class SettingsPatch(BaseModel):
    values: dict[str, Any]


class ImportCandidate(BaseModel):
    file_path: str
    file_size: int
    extension: str
    proposed_platform_slug: str | None = None
    proposed_title: str | None = None
    proposed_game_id: int | None = None


class ImportRunRequest(BaseModel):
    file_paths: list[str]


class TestConnectionResult(BaseModel):
    ok: bool
    message: str


class QualityProfileOut(_ORMBase):
    id: int
    name: str
    is_default: bool
    categories: list[str] = Field(default_factory=list)
    region_order: list[str] = Field(default_factory=list)
    min_size_bytes: int | None = None
    max_size_bytes: int | None = None
    require_verified: bool
    cutoff: int
    reject_regex: list[str] = Field(default_factory=list)
    prefer_regex: list[str] = Field(default_factory=list)


class QualityProfileCreate(BaseModel):
    name: str
    is_default: bool = False
    categories: list[str] = Field(default_factory=list)
    region_order: list[str] = Field(default_factory=lambda: ["USA", "Europe", "Japan", "World"])
    min_size_bytes: int | None = None
    max_size_bytes: int | None = None
    require_verified: bool = False
    cutoff: int = 0
    reject_regex: list[str] = Field(default_factory=list)
    prefer_regex: list[str] = Field(default_factory=list)


class QualityProfilePatch(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    is_default: bool | None = None
    categories: list[str] | None = None
    region_order: list[str] | None = None
    min_size_bytes: int | None = None
    max_size_bytes: int | None = None
    require_verified: bool | None = None
    cutoff: int | None = None
    reject_regex: list[str] | None = None
    prefer_regex: list[str] | None = None

    _not_null = field_validator(
        "name",
        "is_default",
        "require_verified",
        "cutoff",
        "categories",
        "region_order",
        "reject_regex",
        "prefer_regex",
    )(refuse_null)


class IndexerStatusOut(BaseModel):
    name: str
    kind: str
    configured: bool
    base_url: str | None = None
    detail: str | None = None


class ReleaseOut(BaseModel):
    indexer: str
    title: str
    download_url: str
    info_hash: str | None = None
    size_bytes: int
    seeders: int | None = None
    publish_date: str | None = None
    categories: list[int] = Field(default_factory=list)


class CardigannLoadError(BaseModel):
    path: str
    message: str
