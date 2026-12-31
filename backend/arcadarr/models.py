"""SQLAlchemy ORM models.

Core entities: ``Platform``, ``Game``, ``Edition``, ``Grab``, ``Setting``.
``Game.status`` is derived — call ``services.game_status.recompute(game)``
after any mutation. Never set it directly in business logic.
"""

from __future__ import annotations

import enum
import secrets
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    TypeDecorator,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class GameStatus(str, enum.Enum):
    WANTED = "wanted"
    GRABBING = "grabbing"
    DOWNLOADING = "downloading"
    IMPORTING = "importing"
    OWNED = "owned"
    UNMONITORED = "unmonitored"


class VerificationStatus(str, enum.Enum):
    VERIFIED_NOINTRO = "verified_nointro"
    VERIFIED_REDUMP = "verified_redump"
    UNVERIFIED = "unverified"
    BAD_DUMP = "bad_dump"


class GrabStatus(str, enum.Enum):
    GRABBED = "grabbed"
    DOWNLOADING = "downloading"
    IMPORTING = "importing"
    IMPORTED = "imported"
    FAILED = "failed"


class EditionSource(str, enum.Enum):
    AUTO = "auto"
    MANUAL = "manual"


class Clipped(TypeDecorator):
    """Text from outside (a metadata provider, an indexer, a download client)
    that is cut to fit its column on Postgres, which refuses a longer value
    where SQLite keeps it whole: a long release name mustn't stop a search.
    SQLite is left as it was. Used only for text nothing looks rows up by or
    compares: paths, web addresses, game titles and release names are Text
    instead, as a cut one is wrong or stops matching (a blocked release is
    known by its whole name, as the indexer sends it)."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if isinstance(value, str) and dialect.name != "sqlite" and self.impl.length:
            return value[: self.impl.length]
        return value


# A whole number is 64 bits on Postgres too, as on SQLite (whose INTEGER always
# is). Postgres's own integer is 32 bits, and every value sent for one is cast
# to it, so an id past 2**31 in an address was an "integer out of range" 500
# where SQLite answers a plain 404. SQLite keeps INTEGER: its id columns stay
# the rowid. Postgres databases made before this keep their 32-bit columns;
# comparing them with a 64-bit value works, and a value too big to save is a
# 422 (main.py).
# The longest game title Arcadarr takes. The column is Text, but the title is
# in two indexes, and Postgres refuses an index entry past about 2,700 bytes:
# 255 characters is at most 1,020. Each way a title comes in checks it there
# (a 422, or the row is skipped), so nothing is cut.
MAX_TITLE = 255


def title_fits(title: str) -> bool:
    return len(title) <= MAX_TITLE


WHOLE_NUMBER = Integer().with_variant(BigInteger(), "postgresql")


class Base(DeclarativeBase):
    type_annotation_map = {int: WHOLE_NUMBER}


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _default_region_priority() -> list[str]:
    return ["USA", "Europe", "Japan", "World"]


def _value_enum(enum_cls):
    """Build a SQLAlchemy Enum that stores ``e.value`` rather than ``e.name``."""
    return SAEnum(
        enum_cls,
        native_enum=False,
        values_callable=lambda e: [m.value for m in e],
    )


class PlatformCategory(str, enum.Enum):
    HOME_CONSOLE = "home_console"
    HANDHELD = "handheld"
    ARCADE = "arcade"
    PC = "pc"
    COMPUTER = "computer"
    OTHER = "other"


class Platform(Base):
    __tablename__ = "platform"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    short_name: Mapped[str | None] = mapped_column(String(32), default=None)
    manufacturer: Mapped[str | None] = mapped_column(String(64), default=None)
    year_released: Mapped[int | None] = mapped_column(default=None)

    igdb_id: Mapped[int | None] = mapped_column(default=None)
    thegamesdb_id: Mapped[int | None] = mapped_column(default=None)
    mobygames_id: Mapped[int | None] = mapped_column(default=None)

    rom_extensions: Mapped[list] = mapped_column(JSON, default=list)
    folder_name: Mapped[str] = mapped_column(String(255))
    region_priority: Mapped[list] = mapped_column(JSON, default=_default_region_priority)
    category: Mapped[str | None] = mapped_column(String(32), default=None)

    # Operator opt-in. Nullable so _add_missing_columns can backfill on
    # upgrade; the API treats None as "enabled" so existing installs
    # default to all platforms on. Auto-grab and discovery loops should
    # honour this (see services/discovery.py + services/grab_sweep.py).
    enabled: Mapped[bool | None] = mapped_column(default=True)

    # Optional command-line template the operator copies / runs to
    # launch a ROM in their emulator of choice. Tokens:
    #   {file}, {filename}, {file_dir}, {title}, {platform_slug},
    #   {platform_folder}
    # Resolution lives in services/launch.py — Arcadarr never executes
    # the command itself; it only renders the template and hands the
    # string back to the operator.
    launch_command: Mapped[str | None] = mapped_column(String(512), default=None)
    # Several library folders: where this system's new files go (None: the
    # default folder; services/library_folders.target_for).
    library_folder_id: Mapped[int | None] = mapped_column(default=None)

    games: Mapped[list[Game]] = relationship(back_populates="platform", cascade="all, delete-orphan")


class Game(Base):
    __tablename__ = "game"
    __table_args__ = (Index("ix_game_platform_title", "platform_id", "title"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(Text, index=True)
    slug: Mapped[str] = mapped_column(String(255), index=True)
    platform_id: Mapped[int] = mapped_column(ForeignKey("platform.id"))

    igdb_id: Mapped[int | None] = mapped_column(default=None)
    thegamesdb_id: Mapped[int | None] = mapped_column(default=None)
    mobygames_id: Mapped[int | None] = mapped_column(default=None)
    screenscraper_id: Mapped[int | None] = mapped_column(default=None)
    retroachievements_id: Mapped[int | None] = mapped_column(default=None)

    franchise_id: Mapped[int | None] = mapped_column(ForeignKey("franchise.id"), default=None, index=True)

    cover_url: Mapped[str | None] = mapped_column(Text, default=None)
    # Box art found in an ES-DE media folder beside the library
    # (services.local_media). Served by /api/games/{id}/cover, never sent out.
    local_cover_path: Mapped[str | None] = mapped_column(Text, default=None)
    # A title screen or screenshot from that same folder, shown while the game
    # has no box art (services.local_media). Never box art itself: it doesn't
    # count in has_cover, and /cover doesn't serve it.
    screenshot_path: Mapped[str | None] = mapped_column(Text, default=None)
    # When IGDB was last asked for this game's box art (services.online_art).
    online_art_checked_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    # How many discs the game's files make up; None for a single-disc game
    # (services.multi_disc).
    disc_count: Mapped[int | None] = mapped_column(default=None)
    description: Mapped[str | None] = mapped_column(Text, default=None)
    developer: Mapped[str | None] = mapped_column(Clipped(255), default=None)
    publisher: Mapped[str | None] = mapped_column(Clipped(255), default=None)
    release_date: Mapped[date | None] = mapped_column(Date, default=None)
    genres: Mapped[list] = mapped_column(JSON, default=list)
    rating: Mapped[float | None] = mapped_column(default=None)

    # Several library folders: where this game's new files go (None: its
    # system's folder; services/library_folders.target_for).
    library_folder_id: Mapped[int | None] = mapped_column(default=None)
    monitored: Mapped[bool] = mapped_column(default=True)
    status: Mapped[GameStatus] = mapped_column(_value_enum(GameStatus), default=GameStatus.WANTED)
    field_locks: Mapped[list] = mapped_column(JSON, default=list)

    added_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    last_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    # Search back-off (services.search_backoff): when the grab sweep last
    # searched for this game and how many searches in a row found nothing.
    last_searched_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    search_misses: Mapped[int | None] = mapped_column(default=0)

    platform: Mapped[Platform] = relationship(back_populates="games")

    @property
    def has_cover(self) -> bool:
        return bool(self.cover_url or self.local_cover_path)

    @property
    def has_screenshot(self) -> bool:
        """No box art, but a screenshot to show instead."""
        return bool(self.screenshot_path) and not self.has_cover

    editions: Mapped[list[Edition]] = relationship(back_populates="game", cascade="all, delete-orphan")
    grabs: Mapped[list[Grab]] = relationship(back_populates="game", cascade="all, delete-orphan")


class Edition(Base):
    __tablename__ = "edition"

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("game.id"), index=True)
    release_id: Mapped[int | None] = mapped_column(ForeignKey("release.id"), default=None, index=True)

    file_path: Mapped[str] = mapped_column(Text)
    file_size: Mapped[int] = mapped_column(BigInteger, default=0)

    region: Mapped[str] = mapped_column(Clipped(32), default="Unknown")
    revision: Mapped[str | None] = mapped_column(Clipped(32), default=None)
    language_code: Mapped[str | None] = mapped_column(String(8), default=None)

    verification_status: Mapped[VerificationStatus] = mapped_column(
        _value_enum(VerificationStatus), default=VerificationStatus.UNVERIFIED
    )
    verification_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    quality_score: Mapped[int] = mapped_column(default=0)
    source: Mapped[EditionSource] = mapped_column(_value_enum(EditionSource), default=EditionSource.AUTO)

    added_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    game: Mapped[Game] = relationship(back_populates="editions")


class Grab(Base):
    __tablename__ = "grab"

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("game.id"), index=True)

    indexer_name: Mapped[str] = mapped_column(Clipped(128))
    release_title: Mapped[str] = mapped_column(Text)
    release_url: Mapped[str] = mapped_column(Text)
    info_hash: Mapped[str | None] = mapped_column(String(64), index=True, default=None)

    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    seeders: Mapped[int | None] = mapped_column(default=None)
    region: Mapped[str | None] = mapped_column(Clipped(32), default=None)
    revision: Mapped[str | None] = mapped_column(Clipped(32), default=None)

    status: Mapped[GrabStatus] = mapped_column(_value_enum(GrabStatus), default=GrabStatus.GRABBED)
    failure_reason: Mapped[str | None] = mapped_column(Text, default=None)
    retry_count: Mapped[int | None] = mapped_column(default=0)
    retry_after_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    # Download care (services.download_care): last progress seen and when it
    # last moved (progress_seen -1 = "not in the client since then"), whether
    # the indexer is a private tracker (None = not known yet), and when
    # Arcadarr removed the torrent from the client.
    progress_seen: Mapped[float | None] = mapped_column(default=None)
    progress_changed_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    private: Mapped[bool | None] = mapped_column(default=None)
    removed_from_client_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    game: Mapped[Game] = relationship(back_populates="grabs")


class BlocklistEntry(Base):
    """A release the grab sweep must not pick again for this game: it was
    refused by the indexer or the client, or its download stalled, errored or
    vanished. Removing the entry (Activity page) allows it again."""

    __tablename__ = "blocklist_entry"

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"), index=True)
    release_title: Mapped[str] = mapped_column(Text)
    indexer_name: Mapped[str | None] = mapped_column(Clipped(128), default=None)
    reason: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class Setting(Base):
    """Flat key/value store backing ``runtime_config``."""

    __tablename__ = "setting"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text, default=None)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class DatSource(Base):
    """A remote URL the dat fetcher pulls dat / xml files from.

    The operator provides the URL — we don't auto-discover from
    No-Intro / Redump because neither has a clean public API for that.
    Most operators bake credentials directly into the URL (or use a
    pre-signed URL). For private mirrors, ``auth_header`` carries an
    optional ``Authorization`` value.
    """

    __tablename__ = "dat_source"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    url: Mapped[str] = mapped_column(Text)
    classification: Mapped[str] = mapped_column(String(32), default="unknown")
    auth_header: Mapped[str | None] = mapped_column(String(512), default=None)
    enabled: Mapped[bool] = mapped_column(default=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    last_status: Mapped[str | None] = mapped_column(Clipped(64), default=None)
    last_size_bytes: Mapped[int | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class ApiKey(Base):
    """Named API keys for external clients.

    The plaintext key is shown to the operator exactly once at
    creation time; the database stores only a SHA-256 hash so a
    compromised DB dump doesn't leak working credentials. We also
    track ``last_used_at`` so the operator can spot stale keys.
    """

    __tablename__ = "api_key"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    key_prefix: Mapped[str] = mapped_column(String(8))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    revoked: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)


class LibraryAuditIssue(Base):
    """Diagnostic row produced by ``services.library_audit.run_library_audit``.

    The table is wiped at the start of each audit run — these are the
    "currently open" issues, not history. (History lives in /api/history
    via Grab events.)"""

    __tablename__ = "library_audit_issue"

    id: Mapped[int] = mapped_column(primary_key=True)
    edition_id: Mapped[int | None] = mapped_column(ForeignKey("edition.id"), default=None)
    game_id: Mapped[int | None] = mapped_column(ForeignKey("game.id"), default=None)
    game_title: Mapped[str | None] = mapped_column(Clipped(255), default=None)
    kind: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str | None] = mapped_column(Text, default=None)
    file_path: Mapped[str | None] = mapped_column(Text, default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class DiscoveredCandidate(Base):
    """A metadata candidate the discovery loop surfaced as new on a
    monitored platform. Operators triage these on the Discover page —
    add to library, dismiss, or just leave them sitting.

    ``(provider, provider_id)`` is unique so the loop can ``upsert``
    on subsequent passes without creating duplicates."""

    __tablename__ = "discovered_candidate"
    __table_args__ = (Index("ix_discovered_provider_pid", "provider", "provider_id", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    provider_id: Mapped[str] = mapped_column(String(64))

    title: Mapped[str] = mapped_column(Text)  # compared with the library's titles
    platform_slug: Mapped[str | None] = mapped_column(String(64), default=None)
    cover_url: Mapped[str | None] = mapped_column(Text, default=None)
    description: Mapped[str | None] = mapped_column(Text, default=None)
    release_date: Mapped[str | None] = mapped_column(Clipped(32), default=None)

    dismissed: Mapped[bool] = mapped_column(default=False)
    added_game_id: Mapped[int | None] = mapped_column(ForeignKey("game.id"), default=None)

    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class QualityProfile(Base):
    """One profile per platform category. ``pick_release`` consults the
    profile whose ``categories`` includes the candidate game's platform
    category. Falls back to a default profile when nothing matches."""

    __tablename__ = "quality_profile"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    is_default: Mapped[bool] = mapped_column(default=False)

    categories: Mapped[list] = mapped_column(JSON, default=list)
    region_order: Mapped[list] = mapped_column(JSON, default=_default_region_priority)
    min_size_bytes: Mapped[int | None] = mapped_column(BigInteger, default=None)
    max_size_bytes: Mapped[int | None] = mapped_column(BigInteger, default=None)
    require_verified: Mapped[bool] = mapped_column(default=False)
    cutoff: Mapped[int] = mapped_column(default=0)
    reject_regex: Mapped[list] = mapped_column(JSON, default=list)
    prefer_regex: Mapped[list] = mapped_column(JSON, default=list)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


# ---------- B18 additions ----------


collection_game = Table(
    "collection_game",
    Base.metadata,
    Column("collection_id", ForeignKey("collection.id", ondelete="CASCADE"), primary_key=True),
    Column("game_id", ForeignKey("game.id", ondelete="CASCADE"), primary_key=True),
)


class Collection(Base):
    """Operator-curated grouping of games (e.g. 'JRPGs', 'GOTY 2025')."""

    __tablename__ = "collection"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class Franchise(Base):
    """A series of related games (Castlevania, Final Fantasy, etc.)."""

    __tablename__ = "franchise"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    igdb_id: Mapped[int | None] = mapped_column(default=None, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class MonitorRule(Base):
    """Auto-monitor rule applied during the discovery loop."""

    __tablename__ = "monitor_rule"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(32))
    value: Mapped[str] = mapped_column(String(255))
    platform_slug: Mapped[str | None] = mapped_column(String(64), default=None)
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class IndexerHealth(Base):
    """Rolling success / failure counters per configured indexer."""

    __tablename__ = "indexer_health"

    name: Mapped[str] = mapped_column(String(128), primary_key=True)
    success_count: Mapped[int] = mapped_column(default=0)
    fail_count: Mapped[int] = mapped_column(default=0)
    total_latency_ms: Mapped[int] = mapped_column(BigInteger, default=0)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    last_fail_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    last_status: Mapped[str | None] = mapped_column(Clipped(255), default=None)


# ---------- B19 additions ----------


class Release(Base):
    """Optional layer between Game and Edition for distinct releases
    (regional variants, remasters, deluxe editions). Edition.release_id
    null means "directly under the Game" — Release is purely additive."""

    __tablename__ = "release"

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("game.id"), index=True)
    name: Mapped[str] = mapped_column(Clipped(255))
    region: Mapped[str | None] = mapped_column(Clipped(32), default=None)
    revision: Mapped[str | None] = mapped_column(Clipped(32), default=None)
    release_date: Mapped[date | None] = mapped_column(Date, default=None)
    notes: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class CompanionFile(Base):
    """Save states, cheat files, patch files alongside ROMs. Stored at
    ARCADARR_DATA_DIR/companions/<game_id>/<id>.<ext>."""

    __tablename__ = "companion_file"

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("game.id"), index=True)
    edition_id: Mapped[int | None] = mapped_column(ForeignKey("edition.id"), default=None, index=True)
    kind: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(Clipped(255))
    file_path: Mapped[str] = mapped_column(Text)
    file_size: Mapped[int] = mapped_column(BigInteger, default=0)
    content_type: Mapped[str | None] = mapped_column(String(64), default=None)
    notes: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class Artwork(Base):
    """Per-game artwork beyond the primary cover."""

    __tablename__ = "artwork"

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("game.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    file_path: Mapped[str] = mapped_column(Text)
    file_size: Mapped[int] = mapped_column(BigInteger, default=0)
    content_type: Mapped[str | None] = mapped_column(String(64), default=None)
    source_url: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class IncomingWebhook(Base):
    """Operator-defined named webhook receiver.

    External systems POST to /api/webhooks/incoming/{name} with the
    shared ``token`` (HMAC, header-or-query). The ``action`` decides
    what runs in-process when the call lands.

    Built-in actions (kept tight on purpose, expand as use cases come
    in): ``run_grab_sweep``, ``run_rescan``, ``monitor_igdb`` (body
    expects ``{"igdb_id": <int>}``), ``noop`` (auditing only).
    """

    __tablename__ = "incoming_webhook"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    token: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(64))
    enabled: Mapped[bool] = mapped_column(default=True)
    last_called_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    call_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


# ---------- RetroCouch (Apple TV player, api/couch.py) ----------


class CouchProfile(Base):
    """A player on the RetroCouch TV app. Saves and play history hang off it.
    ``name_key`` is the lower-cased name, so names are unique ignoring case."""

    __tablename__ = "couch_profile"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    name_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    color: Mapped[str] = mapped_column(String(16), default="#888888")
    avatar: Mapped[str] = mapped_column(String(64), default="")
    pin_hash: Mapped[str | None] = mapped_column(String(255), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class CouchSave(Base):
    """Metadata for one save kept on disk under ``<data>/couch/saves``."""

    __tablename__ = "couch_save"
    __table_args__ = (Index("ix_couch_save_slot", "profile_id", "game_id", "kind", "slot", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("couch_profile.id", ondelete="CASCADE"), index=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    slot: Mapped[int] = mapped_column(default=0)
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    sha1: Mapped[str] = mapped_column(String(40))
    has_screenshot: Mapped[bool] = mapped_column(default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class CouchPlay(Base):
    """How much a profile has played a game, for "recently played"."""

    __tablename__ = "couch_play"

    profile_id: Mapped[int] = mapped_column(
        ForeignKey("couch_profile.id", ondelete="CASCADE"), primary_key=True
    )
    game_id: Mapped[int] = mapped_column(ForeignKey("game.id", ondelete="CASCADE"), primary_key=True)
    last_played_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
    play_count: Mapped[int] = mapped_column(default=0)
    seconds_played: Mapped[int] = mapped_column(BigInteger, default=0)


class CouchRomCache(Base):
    """Size and SHA-1 of the exact bytes ``GET /api/couch/games/{id}/rom``
    sends for an edition (the ROM itself, or the ROM inside a zip). Valid
    while the source file's path, size and modification time are unchanged."""

    __tablename__ = "couch_rom_cache"

    edition_id: Mapped[int] = mapped_column(ForeignKey("edition.id", ondelete="CASCADE"), primary_key=True)
    src_path: Mapped[str] = mapped_column(Text)
    src_size: Mapped[int] = mapped_column(BigInteger)
    src_mtime_ns: Mapped[int] = mapped_column(BigInteger)
    member: Mapped[str | None] = mapped_column(Text, default=None)
    name: Mapped[str] = mapped_column(Text)
    size: Mapped[int] = mapped_column(BigInteger)
    sha1: Mapped[str] = mapped_column(String(40))
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class CouchDevice(Base):
    """A TV linked to RetroCouch with a code (``api/couch_link.py``). Its key
    works on ``/api/couch/*`` only; the database keeps a SHA-256 of it.
    ``key_hash`` is empty between the web page's Approve and the TV picking
    its key up (one poll later)."""

    __tablename__ = "couch_device"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    platform: Mapped[str] = mapped_column(String(16), default="tvos")
    key_hash: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    last_ip: Mapped[str | None] = mapped_column(String(64), default=None)


class CouchLink(Base):
    """A TV asking to be linked: it shows ``code`` and polls with the secret
    whose SHA-256 is ``poll_secret_hash``. ``status``: pending, approved
    (the web page said yes; ``device_id`` waits for the TV), consumed (the
    TV has its key), denied."""

    __tablename__ = "couch_link"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    code: Mapped[str] = mapped_column(String(6), index=True)
    device_name: Mapped[str] = mapped_column(String(60))
    platform: Mapped[str] = mapped_column(String(16), default="tvos")
    poll_secret_hash: Mapped[str] = mapped_column(String(64))
    client_ip: Mapped[str | None] = mapped_column(String(64), default=None)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("couch_device.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class LibraryFolder(Base):
    """A folder that holds ROMs (Radarr's root folders). Folder 1 is the
    install's own library folder: its path is None and follows
    ARCADARR_LIBRARY_DIR (or the folder the setup wizard saved), as it
    always has."""

    __tablename__ = "library_folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    path: Mapped[str | None] = mapped_column(Text, default=None)
    read_only: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    # How many ROMs the last scan found here; an empty folder that had some
    # is an unmounted share, so it counts as offline.
    last_scan_items: Mapped[int | None] = mapped_column(default=None)
    # The admin said an empty folder really is empty (cleared on purpose), so
    # it's online. Cleared again when a scan finds files there.
    empty_confirmed: Mapped[bool | None] = mapped_column(default=None)


def new_session_version() -> int:
    """A new person's first session number: random, never 1 and under 2**31.

    SQLite gives a removed person's id to the next person added, so a
    number that always started at 1 let the removed person's cookie open the
    new person's account. 1 is kept for user 1 made from the password of
    before roles (migration 4), whose old cookies rely on it."""
    return secrets.randbelow(2**30) + 2


class User(Base):
    """A person who signs in (DESIGN-RULES A8). ``admin`` can do everything;
    ``user`` browses read-only. ``session_version`` goes up on a password
    reset or role change, which ends that person's sessions everywhere.
    ``password_hash`` is empty after ``arcadarr reset-auth`` until a new
    password is set from the sign-in page."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64))
    username_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), default="")
    role: Mapped[str] = mapped_column(String(16), default="user")
    session_version: Mapped[int] = mapped_column(default=new_session_version)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    # The language the pages come in for this person (languages.CODES);
    # None follows the browser.
    language: Mapped[str | None] = mapped_column(String(16), default=None)


class AuditEvent(Base):
    """Recent changes: who added a user, changed a role, reset a password,
    and so on. Never holds a secret. (Not the Library Audit.)"""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
    actor: Mapped[str] = mapped_column(Clipped(128))
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str | None] = mapped_column(Clipped(255), default=None)
    detail: Mapped[str | None] = mapped_column(Text, default=None)
