# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with
code in this repository.

## Project

Arcadarr is an *arr-style ROM library manager. It does for retro games what
Radarr/Sonarr do for movies and TV: monitors wanted titles, sources ROMs from
configured indexers, verifies downloads against No-Intro/Redump hash databases,
organizes files into a configurable folder structure, and surfaces everything
through a polished web UI.

**The name** is a nod to the *arr ecosystem's pirate heritage — "arr" is pirate
speak — combined with "arcade," evoking the culture and history of gaming.

**Primary user:** Self-hosted home lab operator managing a retro ROM library,
typically running alongside Radarr/Sonarr/Prowlarr on a NAS or seedbox. The
target hardware includes Synology NAS, Unraid, and standard Docker hosts.

**Companion apps in the operator's ecosystem:**
- Prowlarr — indexer aggregation (Arcadarr connects to it for ROM sources)
- qBittorrent / Deluge / Transmission — download clients
- Retroid Pocket, MiSTer, RetroPie — end-use devices that consume the library

---

## Tech Stack

- **Backend:** Python 3.11+ · FastAPI · SQLAlchemy 2.0 · SQLite
- **Frontend:** Vite · React · Tailwind CSS
  - Theming: six named themes (see Design section), class-based, user-selectable
  - Font: Rajdhani (body), Orbitron (display/logo/page titles), Share Tech Mono
    (metadata/labels), IBM Plex Mono (Cartridge theme), Press Start 2P (Arcade
    theme logo only)
- **Deployment:** Docker first (multi-arch via GHCR), same `ARCADARR_DATA_DIR`
  single-path-knob convention as Bindarr. Bare-metal, Synology, Unraid installs
  work by setting that env var.

This stack is intentionally identical to Bindarr so the operator can apply the
same mental model across both apps.

---

## Repo Layout

```
arcadarr/
├── CLAUDE.md                    ← this file
├── CHANGELOG.md
├── BACKLOG.md
├── README.md
├── Dockerfile
├── docker-compose.yml
├── .github/
│   └── workflows/
│       ├── test.yml             ← CI: lint + backend tests + frontend tests
│       └── release.yml          ← tag-triggered multi-platform distribution
├── backend/
│   └── arcadarr/
│       ├── main.py              FastAPI app + lifespan starts background loops
│       ├── config.py            Pydantic env settings (ARCADARR_*)
│       ├── runtime_config.py    DB-backed key/value config (UI overrides env)
│       ├── db.py                Engine, SessionLocal, init_db, _add_missing_columns
│       ├── models.py            Game, Edition, Grab, Platform, Setting + enums
│       ├── api/
│       │   ├── __init__.py
│       │   ├── games.py         CRUD + search + per-game actions
│       │   ├── platforms.py     Platform list, filter support
│       │   ├── wanted.py        Wanted list + bulk actions
│       │   ├── queue.py         Active downloads + bulk ops
│       │   ├── history.py       Grab event log
│       │   ├── calendar.py      Release date view + ICS feed
│       │   ├── indexers.py      Prowlarr test + indexer management
│       │   ├── download_clients.py  qBittorrent / Deluge / Transmission / SABnzbd
│       │   ├── metadata.py      Manual rescan triggers
│       │   ├── quality.py       Quality profiles per platform category
│       │   ├── settings.py      Runtime-mutable settings
│       │   ├── notifications.py Notification channel test endpoints
│       │   ├── security.py      API key + forms auth
│       │   ├── import_files.py  Manual import scan + run
│       │   ├── system.py        Status, stats, loop control, health
│       │   └── search.py        Global search across library + IGDB/metadata
│       ├── metadata/
│       │   ├── base.py          MetadataProvider Protocol + GameCandidate
│       │   ├── igdb.py          Primary — IGDB (Twitch/Amazon), free API key
│       │   ├── thegamesdb.py    Secondary — TheGamesDB, community-maintained
│       │   ├── mobygames.py     Tertiary — MobyGames, deepest retro/obscure coverage
│       │   ├── screenscraper.py Quaternary — ScreenScraper, Europe/arcade/MAME
│       │   └── __init__.py      SEARCH_CHAIN, search_metadata(), provider registry
│       ├── indexers/
│       │   ├── prowlarr.py      ProwlarrIndexer.from_config(); typed Release model
│       │   ├── cardigann.py     YAML indexer definition parser (community indexers)
│       │   └── __init__.py      ROM_CATEGORIES + categories_for(platform)
│       ├── verification/
│       │   ├── nointro.py       No-Intro dat file parser + hash lookup
│       │   ├── redump.py        Redump dat file parser + hash lookup
│       │   └── __init__.py      verify_rom(path) → VerificationResult
│       ├── download/
│       │   ├── base.py          DownloadClient Protocol + DownloadJob
│       │   ├── qbittorrent.py
│       │   ├── deluge.py
│       │   ├── transmission.py
│       │   ├── sabnzbd.py
│       │   └── __init__.py      CLIENTS registry + DownloadClientUnavailable
│       ├── organize/
│       │   ├── rename.py        render_path() — configurable token-based renaming
│       │   ├── platforms.py     Platform definitions: folder name, extensions, region
│       │   ├── archives.py      .zip/.tar/.7z/.rar/.zst extraction (feature-detected)
│       │   ├── patching.py      IPS / UPS / BPS apply (pure Python)
│       │   └── compression.py   Optional chdman → CHD, DolphinTool → RVZ
│       ├── services/
│       │   ├── game_status.py   recompute(game) — single source of truth for status
│       │   ├── discovery.py     IGDB/metadata new-release polling
│       │   ├── grab_sweep.py    Auto-grab loop: pick_release(), quality scoring
│       │   ├── import_pipeline.py  Hash verify → organize → notify
│       │   ├── queue_watcher.py 30s loop: match completed torrents to Grabs
│       │   ├── rescan.py        Metadata refresh loop
│       │   ├── quality.py       QualityProfile (region order, size, cutoff)
│       │   ├── intervals.py     Tunable loop intervals, runtime_config-backed
│       │   ├── loop_status.py   Per-loop run history for Schedules panel
│       │   ├── notifications.py emit(event, **ctx) fan-out to all channels
│       │   ├── events.py        In-process pub/sub for WebSocket real-time updates
│       │   ├── backup.py        SQLite online backup + auto-rotation
│       │   └── dates.py         parse_partial_date for provider date strings
│       ├── monitoring/
│       │   └── __init__.py      is_monitored(game) → game.monitored
│       └── security.py          PBKDF2 password hashing, session cookie, API key
├── backend/tests/               pytest suite — aim for 400+ tests at v1
└── frontend/src/
    ├── App.jsx                  Sidebar layout + top console-tab bar + theme toggle
    ├── theme.js                 useTheme() — localStorage-backed, 6 themes
    ├── themes/                  One CSS file per theme (imported conditionally)
    │   ├── arcade.css
    │   ├── cartridge.css
    │   ├── ghost.css
    │   ├── playstation.css
    │   ├── atari.css
    │   └── vapor.css
    ├── api.js                   getJSON / postJSON / patchJSON / del
    ├── useSearch.js             AbortController + 300ms debounce + 60s LRU cache
    ├── components/
    │   ├── GameCard.jsx         Cover art card with monitor toggle + select checkbox
    │   ├── GameDrawer.jsx       Right-side detail drawer with full game info
    │   ├── LibraryToolbar.jsx   Sort · filter chips · view toggle · bulk actions
    │   ├── PlatformBadge.jsx    Console logo/name chip
    │   └── VerificationBadge.jsx  No-Intro ✓ / Redump ✓ / Unverified
    └── pages/
        ├── Dashboard.jsx        Library snapshot + activity + system health
        ├── Games.jsx            Main library browser (all platforms)
        ├── Wanted.jsx           Wanted list + bulk search/monitor
        ├── Calendar.jsx         Upcoming releases + ICS subscription
        ├── History.jsx          Grab event log
        ├── Activity.jsx         Active downloads + failed queue
        ├── Import.jsx           Manual import scan + run
        ├── Platforms.jsx        Platform browser + per-platform stats
        └── Settings.jsx         All config: metadata, indexers, clients, quality,
                                 schedules, notifications, security, maintenance
```

---

## Commands

### Backend (dev)
```sh
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
arcadarr                        # serve on :6502
pytest                          # full test suite
pytest tests/test_grab_sweep.py::test_name  # single test
ruff check arcadarr             # lint
ruff format arcadarr            # format
```

Port 6502 is an easter egg — the MOS Technology 6502 microprocessor powered
the NES (Ricoh 2A03), Atari 2600 (6507), Commodore 64, and Apple II. The most
important chip in the history of home gaming. Also avoids collision with Radarr
(7878), Sonarr (8989), Prowlarr (9696), and Bindarr (8000).

### Frontend (dev)
```sh
cd frontend
npm install
npm run dev                     # :5173, proxies /api to :6502
npm run build                   # writes to ../backend/arcadarr/static
npm test                        # Vitest one-shot
npm run test:watch              # Vitest TDD mode
```

### Docker (prod-like)
```sh
docker compose up --build       # http://localhost:6502, ./data persists
```

---

## Design System

### The six themes

UI is built theme-first. The theme shell (sidebar, topbar, card surfaces,
typography) is locked in before any real data is wired. This prevents layout
regressions as features are added.

Each theme is a CSS file under `frontend/src/themes/` loaded via a
`data-theme` attribute on `<html>`. Tailwind utilities handle layout and
spacing; theme files handle color, typography overrides, and texture.

| Theme | Identity | Primary font | Accent | Background |
|---|---|---|---|---|
| **Arcade** | CRT neon, scanlines | Orbitron + Press Start 2P (logo) | `#ff00aa` / `#00ffcc` | `#0c0c1a` near-black |
| **Cartridge** | Clean dark *arr-native | IBM Plex Mono | `#cba6f7` purple | `#1a1a2e` |
| **Ghost** | Frosted glass, atomic purple | Orbitron + Rajdhani | `#d4a8ff` | `#100820` + glassmorphism |
| **Gray Disc** | Warm console gray | Rajdhani bold | PS button colors | `#e6e8ec` gray |
| **Woodgrain** | Wood + orange | Orbitron + Rajdhani | `#e06820` orange | `#1a1208` + wood strip |
| **Vapor** | Synthwave pink-to-cyan | Orbitron | `#ff6ec7` / `#00e5ff` | `#080016` |

### Theme-specific details

**Ghost** — cards use `backdrop-filter: blur(16px)` with
`background: rgba(255,255,255,0.06)` and a top-edge inner highlight
(`box-shadow: inset 0 1px 0 rgba(255,255,255,0.12)`). The sidebar is
`backdrop-filter: blur(20px)`. This is the signature theme — atomic purple
N64/GBC energy.

**Gray Disc** (id `playstation`) — sidebar nav icon colors follow button mapping:
✕ = `#4169e1` (blue), ○ = `#dc143c` (red), △ = `#228b22` (green),
□ = `#8b008b` (purple). Background has a subtle tiled SVG pattern of
the four symbols (opacity ~0.04) replicating the PS5 faceplate texture.
The 30th Anniversary Collection gray (`#e6e8ec`) is the base.

**Woodgrain** (id `atari`) — a 5px wood-grain strip (CSS repeating-gradient,
`#6b4220 → #8b5a2a → #5a3618`) runs across the top of the content area,
referencing the 2600's woodgrain fascia. Orange `#e06820` is the only
accent — same as the 2600 joystick button ring.

**Arcade** — scanline overlay on cover art placeholders
(`repeating-linear-gradient` of 2px transparent / 2px rgba black).
Logo uses `text-shadow: 0 0 10px #ff00aa88`.

### Layout rules

Build the full UI shell first with mock/static data. Lock the layout before
wiring real APIs. Key layout invariants:

- Sidebar: 160px fixed, scrollable nav, logo at top
- Top console-tab bar: platform filter tabs (All / NES / SNES / N64 / PS1 /
  GBA / etc.) + global search right-aligned
- Content: fluid, min-height fills viewport
- Mobile: sidebar collapses to bottom nav bar (4 primary destinations + More)
  matching Bindarr's mobile pattern
- Card grid: `repeat(auto-fill, minmax(160px, 1fr))` — responsive, no fixed
  column count

---

## Data Model

### Core entities

**Platform** — a gaming system (NES, SNES, N64, PS1, GBA, Atari 2600, etc.)
```
Platform
  id, slug (e.g. "n64"), name ("Nintendo 64")
  short_name ("N64"), manufacturer, year_released
  igdb_id, thegamesdb_id, mobygames_id
  rom_extensions ([".z64", ".n64", ".v64"])
  folder_name (configurable, default e.g. "Nintendo - Nintendo 64")
  region_priority (["USA", "Europe", "Japan", "World"])
```

**Game** — one game title, associated with one Platform
```
Game
  id, title, slug
  platform_id → Platform
  igdb_id, thegamesdb_id, mobygames_id, screenscraper_id
  cover_url, description, developer, publisher
  release_date, genres (JSON array), rating
  monitored (bool)
  status (enum: wanted / grabbing / downloading / importing / owned / unmonitored)
  field_locks (JSON — list of fields protected from metadata overwrites)
  added_at, last_refreshed_at
```

**Edition** — a specific ROM file that satisfies a Game
```
Edition
  id
  game_id → Game
  file_path, file_size
  region (USA / Europe / Japan / World / Unknown)
  revision (e.g. "Rev A", "v1.1")
  language_code
  verification_status (enum: verified_nointro / verified_redump / unverified / bad_dump)
  verification_hash (SHA-1 or MD5 from dat file)
  quality_score (int, derived from verification + region + revision)
  source (enum: auto / manual)
  added_at
```

**Grab** — a download attempt
```
Grab
  id
  game_id → Game
  indexer_name, release_title, release_url
  info_hash (magnet/torrent hash)
  size_bytes, seeders
  region, revision
  status (enum: grabbed / downloading / importing / imported / failed)
  failure_reason
  created_at, updated_at
```

### Status lifecycle

`Game.status` is **derived** — always call `services.game_status.recompute(game)`
after mutating monitored, Grabs, or Editions. Never set it directly in business logic.

```
wanted → grabbing → downloading → importing → owned
                                              ↓
                                    (upgrade path if below cutoff)
```

### ROM verification

No-Intro and Redump maintain `.dat` XML files listing verified clean dumps with
SHA-1 hashes. Arcadarr loads these dat files from `ARCADARR_DATA_DIR/dats/` and
uses them for two purposes:

1. **Import verification** — when a download completes, hash the ROM and check
   against the loaded dat. Result stored on Edition as `verification_status`.
2. **Quality scoring** — `verified_nointro` or `verified_redump` earns the
   highest quality score. Unverified ROMs score lower. Bad dumps are flagged.

Operators download dat files from no-intro.org and redump.org and drop them in
the dats directory. Arcadarr scans and indexes them on startup. No internet
fetching of dats — operator controls which sets are loaded.

---

## Metadata Sources

Four sources in priority order. Each is a pluggable provider implementing
`MetadataProvider` Protocol from `metadata/base.py`.

| Priority | Source | Strength | API key required |
|---|---|---|---|
| 1 | **IGDB** | Best modern + major retro, 200k+ titles | Yes — free at api.igdb.com |
| 2 | **TheGamesDB** | Strong retro, community-maintained | Yes — free |
| 3 | **MobyGames** | Deepest obscure/pre-NES coverage | Yes — free tier |
| 4 | **ScreenScraper** | Europe focus, arcade/MAME specialist | Yes — free |

### API key UX

All four sources ship pre-configured but disabled. The setup wizard prompts
the operator to get and enter each key, with direct links to each registration
page. Style: "Get your free IGDB API key at api.igdb.com — takes 60 seconds."

Provider classes gate on key presence: `from_config()` returns None when key
is missing, the search chain skips and continues to the next provider.
Endpoints return a clear "configure IGDB in Settings → Metadata" message rather
than a silent failure.

### Search chain

`metadata/__init__.py::SEARCH_CHAIN` runs providers in priority order,
merges candidates by title similarity, and returns a ranked list. The chain
is platform-aware: ScreenScraper is promoted for arcade/MAME platforms.

Cover art is stored locally in `ARCADARR_DATA_DIR/covers/<game_id>.<ext>`.
Manual cover upload supported via `POST /api/games/{id}/cover`.

---

## Indexers & ROM Sourcing

### Prowlarr integration

Arcadarr connects to Prowlarr exactly as Radarr/Sonarr do — via the Prowlarr
API, using ROM-specific Newznab/Torznab categories. ROM categories:

| Category ID | Description |
|---|---|
| 4320 | Games/Other (generic fallback) |
| 4340 | Games/Handheld |
| 4380 | Games/ROM |
| 4400 | Games/MAME |
| 4450 | Games/PS1 (and other console-specific where available) |

`indexers/prowlarr.py` maps platform slugs to category sets. Operators
configure Prowlarr URL + API key in Settings → Indexers.

### Cardigann-style YAML indexers

For ROM sites not in Prowlarr, Arcadarr supports community-contributed YAML
indexer definitions (format inspired by Prowlarr's Cardigann). Definition files
live in `ARCADARR_DATA_DIR/indexers/`. Arcadarr parses and queries them at
search time.

`indexers/cardigann.py` handles:
- Site URL, search URL template
- Response parsing (HTML CSS selectors or JSON path)
- Result field mapping (title, size, seeders, magnet/download URL)
- Per-indexer rate limiting

This enables community-contributed indexers without touching core code.

### Quality profiles

One `QualityProfile` per platform category (handhelds, home consoles, arcade,
PC). Profile fields:
- `region_order` — preferred regions in order (e.g. `["USA", "Europe", "Japan"]`)
- `min_size_bytes` / `max_size_bytes` — guard rails
- `require_verified` — if True, only No-Intro/Redump verified ROMs are grabbed
- `cutoff` — editions below this quality score trigger upgrade re-grabs
- `reject_regex` / `prefer_regex` — custom release title filters

`services/grab_sweep.py::pick_release()` is pure and unit-tested. It applies
region order, size filters, verification requirement, and regex rules to rank
candidates. The highest-scoring release above cutoff wins.

---

## Background Loops

Four asyncio loops started by `main.py::lifespan`. All cancel cleanly on
shutdown. Intervals are tunable via Settings → Schedules and persisted to
`runtime_config`.

| Loop | Default | Bounds | Purpose |
|---|---|---|---|
| `queue_watcher` | 30s | 5s – 5min | Match completed torrents (category=`arcadarr`) to Grabs by info_hash; run import pipeline |
| `grab_sweep` | 30min | 1min – 24h | Find eligible (game) targets; pick best release; hand to download client |
| `discovery` | 6h | 5min – 7d | Poll metadata providers for new releases by monitored platform/franchise |
| `rescan` | 24h | 1h – 7d | Re-fetch missing cover/description/release-date for games in library |

Manual triggers: `POST /api/system/loops/{name}/run`.
Each loop calls `loop_status.record_run(name, result)`. `GET /api/system/loops`
exposes last-run/next-run/last-result for the Schedules panel.

### Auto-grab eligibility

A game is eligible when:
- `game.monitored = True`
- No `GRABBED` or `DOWNLOADING` Grab exists for that game
- Either no `Edition` exists, OR the existing Edition's quality score is below
  the profile's cutoff (upgrade path)

Cap: 5 games/sweep, 1s pacing between Prowlarr calls.

---

## Import Pipeline

`services/import_pipeline.import_grab(session, grab, content_path)` is the
canonical import unit of work:

1. **Identify ROM file** — find the largest file with a platform-valid extension
2. **Hash and verify** — SHA-1/MD5 against loaded No-Intro/Redump dat files
3. **Score quality** — verification status + region + revision → quality_score
4. **Check upgrade** — if existing Edition exists, only proceed if new score > old score
5. **Organize** — `render_path()` → hardlink to library (copy fallback for cross-fs)
6. **Create Edition row** — with verification result, score, region, file_path
7. **Recompute status** — `game_status.recompute(game)`
8. **Notify** — `notifications.emit("imported", ...)`

Move is never used — hardlink preserves seeding. Upgrade replaces old Edition
only after new copy succeeds, so a failed upgrade leaves existing ROM intact.

### Configurable file structure

Operators define folder/filename templates per platform category using tokens:

```
{platform_folder}/{title} ({year}) [{region}] [{revision}]{ext}
```

Available tokens: `{platform_folder}`, `{title}`, `{year}`, `{region}`,
`{revision}`, `{publisher}`, `{developer}`, `{verification}`, `{ext}`.

`organize/rename.py::render_path()` is pure and unit-tested. Bad templates
(unknown tokens) fall back to a safe default rather than breaking the pipeline.

Preset profiles available in the setup wizard:
- **No-Intro standard** — `{platform_folder}/{title} ({year})` (matches No-Intro naming)
- **Retroid Pocket** — folder structure matching RP4 Pro / RP5 expectations
- **RetroPie** — EmulationStation-compatible structure
- **MiSTer** — per-core folder layout
- **Custom** — operator-defined

---

## Setup Wizard

First-run wizard (shown when DB is empty). Inspired by Trash Guides — opinionated,
well-documented, no assumptions required.

Steps:
1. **Device profile** — selects preset file structure (Retroid Pocket / RetroPie /
   MiSTer / PC / Custom). Pre-configures folder templates for the operator's use case.
2. **Library root** — set `ARCADARR_LIBRARY_DIR`, verify write access.
3. **Dat files** — guide to downloading No-Intro and Redump dat files. Arcadarr
   scans and reports how many titles are indexed.
4. **Metadata** — walk through IGDB → TheGamesDB → MobyGames → ScreenScraper
   API key entry with direct registration links.
5. **Indexers** — Prowlarr URL + API key, or skip. Option to add Cardigann YAML
   indexers.
6. **Download client** — qBittorrent / Deluge / Transmission / SABnzbd.
   Pre-fills category as `arcadarr`.
7. **Platforms** — enable the platforms you own. Sets monitoring defaults.
8. **Quality profiles** — choose region preference, whether to require verified
   ROMs, upgrade policy. Sensible defaults shown.
9. **Done** — summary of what's configured, links to first-run tasks.

Wizard is re-enterable from Settings → Setup Wizard.

---

## API Key & Authentication

Same pattern as Bindarr:
- **API key** (Settings → Security) — 40-char hex, `X-Api-Key` header or
  `?api_key=` query param for clients that can't set headers.
- **Forms auth** (optional) — HMAC-signed session cookie, PBKDF2-SHA256 passwords.
  Single-operator, no multi-user in v1.
- **`arcadarr reset-auth` CLI** — wipes auth config for forgotten-password recovery.
- **WebSocket auth** on `/ws/events` — cookie OR `X-Api-Key` OR open mode.

External integrations (Prowlarr, download clients, future Overseerr fork) always
use `X-Api-Key` regardless of forms-mode state.

---

## Notifications

`services/notifications.emit(event, **ctx)` — fire-and-forget via
`asyncio.get_running_loop().create_task`. `ctx` must be primitive types only
(strings/ints/bools/None) — the task may run after the originating session closes.

Channels (all per-toggle in Settings → Notifications):
- Discord webhook
- ntfy
- Pushover
- Slack
- Generic webhook
- SMTP/email

Events: `imported`, `import_failed`, `grab_failed`, `discovered`, `test`,
`library_audit_alert`, `bad_dump_detected` (new — fires when a grab's ROM
hashes to a known bad dump in the dat file).

Digest mode for `grab_failed` — one daily Discord embed rather than per-fail
spam. Per-fail toggle disables while digest is on.

---

## Real-time Updates

`services/events.py` in-process pub/sub. `GET /api/ws/events` WebSocket
endpoint. Frontend `useEvents` hook with capped exponential-backoff reconnect
(1s → 30s). Powers sidebar activity badge, Activity page, and Dashboard stats.
Polling stays as fallback.

---

## Observability

`GET /metrics` — Prometheus exposition (no external dep):
- `arcadarr_games_total` — by platform, by status
- `arcadarr_editions_total` — by verification_status
- `arcadarr_library_size_bytes`
- `arcadarr_grabs_total` — by status
- `arcadarr_verified_pct` — fraction of editions with verified_nointro or verified_redump

`GET /api/system/health` — db_write check + disk_space check (flags `low_space`
under 1GB on library filesystem).

---

## Database Migrations

`db.init_db` runs `_add_missing_columns()` after `create_all` — introspects each
mapped table and `ALTER TABLE ADD COLUMN`s any nullable column missing from the
live schema. **Adding a nullable column to an existing table is zero-friction.**
Renames, NOT NULL constraints, and type changes still need explicit handling.

---

## Distribution & CI

Same distribution targets and pipeline structure as Bindarr. Build once,
deploy everywhere — tag push triggers all artifact builds.

### CI (`test.yml`)
- Backend: `ruff check`, `pytest` (all tests)
- Frontend: `npm run build`, `npm test`
- Runs on every push and PR

### Release (`release.yml`) — triggered on `v*` tag
- **Docker multi-arch** — linux/amd64 + linux/arm64 via per-arch matrix + manifest
  fan-in, pushed to `ghcr.io/mrjustinstudio/arcadarr`
- **Homebrew tap** — deploy-key auto-sync to `mrjustinstudio/homebrew-arcadarr` repo,
  formula sha256 updated from sdist
- **Helm chart** — chart repo via GitHub Pages (`gh-pages` branch), `helm package`
  + `helm repo index` on tag
- **Umbrel app manifest** — `umbrel-apps/arcadarr/` in release assets
- **CasaOS app manifest** — `casaos-appstore/arcadarr.yml` in release assets
- **Unraid Community Applications template** — XML template in release assets
- **Python sdist** — `hatch build`, uploaded to release assets and PyPI (optional)

### Verification script (`scripts/verify-release.sh`)
Anonymous probes confirming release reachability: GHCR multi-arch manifest,
Homebrew formula sha256 vs sdist, Helm chart-repo, release asset URLs. Exit 0
if all pass, 1 with remediation pointers on failure.

### Public script (`scripts/make-public.sh`)
Flips repo visibility, GHCR package visibility, GitHub Pages. Idempotent.
`--verify` flag chains the verifier.

---

## Architectural Invariants

### Pluggable layers
Metadata providers, indexers, download clients, and notification channels each
have a `Protocol` in `base.py` plus a registry. Each integration's canonical
entry is `<Class>.from_config()` reading via `runtime_config.get_with_fallback(key)`.

Arcadarr **must remain useful** with any combination of integrations absent:
- No Prowlarr → manual import still works
- No dat files → ROMs import as `unverified`, no grab blocking
- No metadata key → library still functions, metadata fields empty
- No download client → wanted list works, grabs fail gracefully

### Seams vs. half-built features
Design seams for future expansion; do not implement speculative features.
A seam is a clean interface. A half-built feature is not.

Planned seams (do not implement in v1):
- Multi-user auth (schema-ready, UI omitted)
- Browser-based ROM streaming (EmulatorJS integration)
- Overseerr-style request portal (separate app)
- "The Vault" console timeline site (separate project)

### Settings store
`Setting` table is a flat key/value store. `api/settings.py::WRITABLE_KEYS`
is the allowlist for PUT. `SECRET_KEYS` controls masking on GET.

### Test conventions
Tests live alongside source as `*.test.{js,jsx}` in frontend,
`tests/test_*.py` in backend. The dev DB is in-memory for tests
(`sqlite:///:memory:`), monkeypatched via fixtures.

---

## Philosophy

- **Opinionated but flexible** — sensible defaults everywhere, escape hatches
  where operators need them (custom folder templates, multiple download clients,
  provider priority, quality profiles, interval tuning, Cardigann indexers).
- **Automation-first** — manual actions are a fallback, not the primary path.
- **Well documented** — both user-facing (setup wizard, Trash Guides-style
  onboarding) and code-level (this file, inline docstrings on services).
- **Don't over-engineer v1** — seams yes, half-built pipelines no.
- **Verification matters** — No-Intro/Redump compliance is a quality standard,
  not an afterthought. Bad dump detection and quality scoring are core, not
  optional.
- **Fits the ecosystem** — operators running Radarr/Sonarr/Prowlarr should feel
  immediately at home. Same UX patterns, same settings layout, same Docker
  conventions.
