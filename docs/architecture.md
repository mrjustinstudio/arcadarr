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

People sign in as an Admin or a User (`users` table, `arcadarr/users.py`;
the auth middleware checks `users.allowed()` and scrubs a User's answers).
Two surfaces:

- **API key** (named keys, per-key rate limiting, header
  `X-Api-Key` or query `?api_key=`)
- **Forms auth** with HMAC-signed session cookie + PBKDF2-SHA256
  passwords

External integrations always use API keys regardless of forms-auth
state. WebSocket `/ws/events` accepts cookie or API key.

CLI: `arcadarr reset-auth [--name NAME]` resets one admin's password
(everyone else keeps theirs) for forgotten-password recovery.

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
is zero-friction. Renames, NOT NULL constraints, type changes and data
moves are numbered migrations in `backend/arcadarr/migrations.py`:
each runs once, in order, in its own transaction, and is recorded in
the `schema_migrations` table. The highest number there is the schema
version (System > Status). A database with a higher number than the
code knows (made by a newer Arcadarr) is refused at start and on
restore. `tests/test_migrations.py` upgrades a database made by v0.11.0
to the current schema.

Before any of that changes an existing database, `init_db` backs it up
when migrations are pending or another version opened it last (the
setting `app.last_version`), named `...-v<old>-before-<new>.db.gz`; no
backup, no upgrade. A newer database, a failed backup or a failed upgrade
is a `migrations.StartupProblem`: the server still starts, nothing else
runs, and `startup_problem.py` answers every page with a plain page
saying what happened (the API and health endpoint get a 503).
`tests/test_upgrade_backup.py` covers it.

Identifier quoting in the migration uses the dialect preparer, so
the same code works on Postgres + SQLite.

## Library folders

`library_folders` (model `LibraryFolder`) lists the folders ROMs are kept
in, Radarr's root folders. Migration 2 adds folder 1 with a NULL path: it
follows `ARCADARR_LIBRARY_DIR` (or the wizard's folder), so nothing moves.
`services/library_folders.py` is the one place that answers:

- where a new file goes, `target_for(session, game)`: the game's
  `library_folder_id`, its platform's, the setting `library_folder_default`,
  then folder 1, skipping read-only and unknown folders;
- which folder a file is in, `folder_of(path, folders)`: the deepest folder
  path it sits under (a relative path is in folder 1). Editions don't
  record it;
- whether a folder is online: listed in its own thread within
  `PROBE_SECONDS` (3 s), and not empty when it's known to hold ROMs
  (`offline_reason`: checking for the first `OFFLINE_AFTER` (30 s) of
  failed or slow listings, then unreachable or hung, or empty; "checking"
  blocks downloads and the audit like offline but isn't warned about;
  `writable()` is `os.access(W_OK)` in a probe thread, and a folder that
  can't be written isn't a target; `POST .../{id}/empty` sets
  `empty_confirmed` for a folder cleared on purpose, undone by the next scan
  that finds files).
  `state(session)` works this out once for a sweep.

Users of it: the import pipeline (raises `OfflineFolder`; the queue
watcher retries, manual import answers 409), the upgrade's recycle step
and `organize/recycle.py` (`ReadOnlyFolder`), gamelist.xml (one per
writable folder holding the system), RetroCouch (`503` for an offline
folder), the audit and its clean-up, the grab sweep, the health checks,
and the in-place scan (`POST /api/library-folders/{id}/scan`, which uses
`services/library_scan.py`: each listing in its own thread with
`LIST_SECONDS` (30 s), linked system folders followed but no links inside
them for new files, and files changed in the last 5 minutes or still
growing left for later). The API is `api/library_folders.py`, the same shape as Bindarr's.

## Real-time updates

In-process pub/sub at `services.events.bus`. `GET /api/ws/events` is a
WebSocket that any frontend hook can subscribe to. Reconnect logic
(capped exponential back-off 1 s → 30 s) is in the React `useEvents`
hook.

The bus is best-effort — if a client misses a frame, it polls on the
next tick. We never depend on event delivery for correctness.

## Page states (frontend)

Every page uses the same pieces for its states, so they look and read the
same everywhere:

- `components/EmptyState.jsx`: `LoadingShimmer` (placeholder shapes, with
  "Still working…" after 5 s), `EmptyState`, `NotSetUp` (grey, with a
  Set up link), `ErrorState` (a plain sentence from `api.describeError`,
  Try again, Show details) and `NotAllowed`.
- `confirm.js` + `components/ConfirmDialog.jsx`: `confirmDialog`,
  `chooseDialog` and `noticeDialog` return promises; `<ConfirmHost />` in
  the shell shows them. The browser's `confirm` / `alert` / `prompt` are
  never used.
- `toast.js` + `components/Toasts.jsx`: `toast.success/info/error`;
  success notes go after 5 s, errors stay until closed.
- `connection.js` + `components/ConnectionBanner.jsx`: `api.js` reports a
  request with no answer (or a 502 / 504); the banner shows only if
  `/api/system/health` fails too, then retries every 5 s. `useFetch`
  keeps a page's last data meanwhile and fetches again on
  `arcadarr:reconnected`.

## Toolbar row (frontend)

Every list page puts a toolbar under its title (`components/PageToolbar.jsx`):
actions on the left as `ToolbarButton` (an icon over a short name), and on
the right `ToolbarMenu`s in the order Options, View, Sort, Filter. A menu
holds `MenuRadio` items (one choice; picking closes the menu) or
`MenuCheck` items (on/off; the menu stays open). Esc and a click outside
close it and give focus back to its button.

View choices people make (view, sort, poster size, columns) go through
`useSaved(key, fallback)` in `saved.js`, kept in this browser as
`arcadarr.<key>`. Pages check a saved value against what they know, so an
old or edited value falls back to the default. Games sorts on the server
(`GET /api/games?sort=`) so paging follows the order.

## Restart and shut down

`services/lifecycle.py`. Work that moves or copies files, or writes many
rows, runs inside `busy("what")` (or the `@busy_work` decorator): imports,
the recycle bin, multi-disc regrouping, backups, gamelist.xml writes and
the library scan. `POST /api/system/restart` and `/shutdown` stop the
library scan between files, wait up to 2 minutes for every busy section to
end, then set `should_exit` on the uvicorn server that `main._serve` keeps,
so open requests finish (up to 10 s) and the loops are cancelled.

After the server stops, `lifecycle.after_server_stopped()` starts the same
command again for a restart, unless Arcadarr runs in a container
(`/.dockerenv`, `/run/.containerenv`, or `ARCADARR_IN_CONTAINER=1`): there
the restart policy brings it back, and Shut down is refused (409) because it
would come straight back too. `GET /api/system/lifecycle` tells the account
menu what to offer and whether a stop is under way.

## Observability

- `GET /metrics` — Prometheus exposition (no external dep).
  Counters by platform, status, verification status; library
  size in bytes; verified percentage.
- `GET /api/system/health` — `db_write` + `disk_space` checks.
  `low_space` flag fires under 1 GB on the library filesystem. The open
  answer's `database` ("ok" / "failing") is what the image's Docker
  HEALTHCHECK reads, so an offline library folder never marks the
  container unhealthy.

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
