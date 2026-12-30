# Architecture

A working operator-facing tour of how Arcadarr's pieces fit together.
For the Claude-flavored design brief, see `CLAUDE.md` at the repo
root.

## High-level shape

```
┌──────────────────────────┐    ┌──────────────────────────┐
│  React SPA               │    │  External integrations   │
│  (frontend/, served by   │    │  Prowlarr, qBittorrent,  │
│   FastAPI's static mount)│    │  IGDB, RetroAchievements │
└────────────┬─────────────┘    └──────────────┬───────────┘
             │                                 │
             ▼                                 ▼
        ┌──────────────────────────────────────────┐
        │  FastAPI app                             │
        │  REST + WebSocket + Prometheus /metrics  │
        └──────┬───────────────┬───────────────────┘
               │               │
               ▼               ▼
        ┌──────────┐    ┌────────────────────────┐
        │ SQLite   │    │  8 asyncio loops       │
        │ or PG    │    │  queue_watcher,        │
        │          │    │  grab_sweep,           │
        └──────────┘    │  discovery, rescan,    │
                        │  backup, library_audit,│
                        │  digest, dat_fetcher   │
                        └────────────────────────┘
```

A single Python process. The backend serves the API + the static SPA
bundle from the same port. There's no separate worker — every long-
running task runs as an asyncio loop inside the FastAPI app.

## Data model

The core entities, in priority order:

| Entity | Cardinality | Purpose |
|---|---|---|
| `Platform` | ~45 seeded, 1 per console/computer/arcade family | Folder layout, ROM extensions, region priority defaults, IGDB/MobyGames id mapping |
| `Game` | per title | Operator-monitored title; carries metadata + the *derived* status |
| `Edition` | per ROM file | The actual file on disk after import; verification + quality score |
| `Release` *(optional)* | per regional/revision variant | Layer between Game and Edition for collectors |
| `Grab` | per download attempt | Audit trail of indexer → download client handoffs |
| `Setting` | flat K/V | Operator config; `WRITABLE_KEYS` allowlists what API can mutate |
| `IncomingWebhook` | per receiver | HMAC-token-authed external triggers |
| `MonitorRule` | per `(kind, value)` | Auto-monitor on developer / publisher / genre / franchise match |
| `Collection` | per group | Operator-curated grouping of games |
| `Franchise` | per series | Auto-populated from IGDB |
| `LibraryAuditIssue` | per detected problem | Diagnostic, wiped each audit run |
| `IndexerHealth` | per indexer | Success/fail counts, latency |
| `CompanionFile` | per save / cheat / patch / manual | Filesystem sidecar |
| `Artwork` | per game | Extra images beyond the primary cover |

`Game.status` is **derived** — call `services.game_status.recompute(game)`
after mutating `monitored`, grabs, or editions. Lifecycle:

```
   wanted → grabbing → downloading → importing → owned
                                                  ↓
                                       (upgrade if below cutoff)
```

`unmonitored` is its own state, applied when `monitored=False`.

## Background loops

Eight loops, all spawned in `main.py::lifespan` and cancelled cleanly
on shutdown. Each is tunable via Settings → Schedules; intervals
persist in `runtime_config`.

| Loop | Default | What it does |
|---|---|---|
| `queue_watcher` | 30 s | Match completed downloads (category=`arcadarr`) to outstanding Grabs by info-hash; trigger import |
| `grab_sweep` | 30 min | Find eligible games, pick best release per quality profile, hand to download client |
| `discovery` | 6 h | Poll metadata providers for new releases on monitored platforms |
| `rescan` | 24 h | Refresh missing cover/description/release-date for in-library games |
| `backup` | 24 h | SQLite online backup (skipped on Postgres), encrypt + ship to optional webhook |
| `library_audit` | 12 h | Walk every Edition, flag missing files / size mismatches / bad-dump verification |
| `digest` | 5 min | Flush queued `grab_failed` notifications as a single Discord embed |
| `dat_fetcher` | 24 h | Download configured No-Intro / Redump dat sources, parse, index |

Manual triggers: `POST /api/system/loops/{name}/run`. Per-loop run
history at `GET /api/system/loops`.

## Pluggable layers

Four extension surfaces, each with a `Protocol` definition and a
registry. Adding a new instance is always:

1. Implement the `Protocol` (e.g. `MetadataProvider`).
2. Implement `from_config()` that returns `None` when keys are missing.
3. Register in the corresponding `__init__.py`.
4. Add the new keys to `api/settings.py`'s `WRITABLE_KEYS` (and
   `SECRET_KEYS` if any are sensitive).

| Protocol | Registry | Existing implementations |
|---|---|---|
| `MetadataProvider` | `metadata.SEARCH_CHAIN` | IGDB, TheGamesDB, MobyGames, ScreenScraper |
| `Indexer` | `indexers.search_all()` | Prowlarr (one), Cardigann YAML (many) |
| `DownloadClient` | `download.CLIENTS` | qBittorrent, Deluge, Transmission, SABnzbd |
| `NotificationChannel` | `notifications.send_to_all()` | Discord, ntfy, Pushover, Slack, generic webhook, SMTP |

## Auth

Single-operator. Two surfaces:

- **API key** (named keys, per-key rate limiting, header
  `X-Api-Key` or query `?api_key=`)
- **Forms auth** with HMAC-signed session cookie + PBKDF2-SHA256
  passwords

External integrations always use API keys regardless of forms-auth
state. WebSocket `/ws/events` accepts cookie or API key.

CLI: `arcadarr reset-auth` wipes auth config for forgotten-password
recovery.

See `auth.md` for the full surface.

No request body over 1 MB is read, signed in or not (`main.MAX_BODY`,
413 past it). Uploads and the routes that take a whole library's list set
their own `max_body_size` on the route, just above the route's own check.

## Settings store

Flat key/value table (`Setting`). Two API rules:

- `WRITABLE_KEYS` is a hardcoded allowlist for `PUT /api/settings`.
  Anything not in the set is rejected even if a malicious client
  tries to slip it through.
- `SECRET_KEYS` is a hardcoded list of values that get masked as
  `***` in `GET /api/settings`. Operators see only the un-secret
  half of their config; secrets stay write-only after first set.

There's no auto-migration of the K/V store across versions; we just
add new keys to the allowlist.

## Database

SQLite by default at `$ARCADARR_DATA_DIR/arcadarr.db`. Set
`ARCADARR_DATABASE_URL` to override (Postgres, MySQL, cloud-managed
DBs). The `db.py` engine factory routes accordingly:

- SQLite: lightweight, single-connection, `check_same_thread=False`
  not needed (we use a session per request).
- Other engines: small connection pool with `pool_pre_ping=True`.

`init_db()` runs `Base.metadata.create_all` on startup, then
`_add_missing_columns` introspects each table and adds any *nullable*
column missing from the live schema. This is forward-only —
adding a `Mapped[X | None] = mapped_column(default=...)` to a model
is zero-friction; renames, NOT NULL constraints, and type changes
need explicit handling.

Identifier quoting in the migration uses the dialect preparer, so
the same code works on Postgres + SQLite.

## Real-time updates

In-process pub/sub at `services.events.bus`. `GET /api/ws/events` is a
WebSocket that any frontend hook can subscribe to. Reconnect logic
(capped exponential back-off 1 s → 30 s) is in the React `useEvents`
hook.

The bus is best-effort — if a client misses a frame, it polls on the
next tick. We never depend on event delivery for correctness.

## Observability

- `GET /metrics` — Prometheus exposition (no external dep).
  Counters by platform, status, verification status; library
  size in bytes; verified percentage.
- `GET /api/system/health` — `db_write` + `disk_space` checks.
  `low_space` flag fires under 1 GB on the library filesystem.

## Distribution

Tags `vX.Y.Z` trigger `release.yml` which publishes:

- Multi-arch Docker (linux/amd64 + linux/arm64) → GHCR
- Helm chart → `gh-pages` branch
- Homebrew formula → tap repo
- Python sdist → release assets (PyPI optional)
- Umbrel / CasaOS / Unraid manifests → release assets

`scripts/verify-release.sh` confirms reachability of every artifact
post-release. The same script runs as the `verify` job in
`release.yml`.

## See also

- [`auth.md`](auth.md) — auth deep-dive
- [`backup.md`](backup.md) — backup format + restore
- `setup-guides/` — device-specific operator walk-throughs
- `CLAUDE.md` (repo root) — design brief
