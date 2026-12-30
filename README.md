# Arcadarr

An *arr-style ROM library manager for retro games. Does for ROMs what
Radarr/Sonarr do for movies and TV: monitors wanted titles, sources ROMs from
configured indexers, verifies downloads against No-Intro/Redump hash databases,
organizes files into a configurable folder structure, and surfaces everything
through a polished web UI.

The name is a nod to the *arr ecosystem's pirate heritage — "arr" is pirate
speak — combined with "arcade".

> **Status:** 0.11.1 beta (0.11.0 was the first public release). Expect rough edges and
> say so in [GitHub issues](https://github.com/mrjustinstudio/arcadarr/issues).
> Multi-arch Docker image (amd64 + arm64), Helm chart, and Umbrel / CasaOS /
> Unraid templates.

![Library page](docs/images/library.png)

## Screenshots

| | |
|---|---|
| ![Dashboard](docs/images/dashboard.png) | ![Library](docs/images/library.png) |
| ![Game drawer](docs/images/game-drawer.png) | ![Quality settings](docs/images/settings-quality.png) |
| ![Setup wizard](docs/images/wizard.png) | |

(Made-up demo data. Re-take them with `npm run e2e:screenshots`; see
`frontend/e2e/02-screenshots.spec.js`.)

## Who it's for

Self-hosted home-lab operators managing a retro ROM library, typically
running alongside Radarr/Sonarr/Prowlarr on a NAS or seedbox. Target hardware:
Synology NAS, Unraid, or any standard Docker host. End-use devices: Retroid
Pocket, MiSTer, RetroPie, Steam Deck.

## Features

### Library
- 50+ systems seeded (NES through PS2, GameCube/Wii, GBA/DS, arcade, home computers)
- Six selectable themes — Arcade, Cartridge, Ghost, Gray Disc, Woodgrain, Vapor
- A reading font for every theme (Settings → Appearance): Standard (the
  device's own font, as in Bindarr and Requestarr; the default), Easy reading
  (Atkinson Hyperlegible), Clean (Inter), Classic (IBM Plex Sans), Lexend, or
  Arcade (each theme's own fonts). All fonts ship with Arcadarr; nothing loads
  from Google
- Works on phones: under 768 px a menu button slides the sidebar in; wider,
  the sidebar folds to an icon rail (remembered per browser)
- PWA install + offline shell
- Dashboard, Library browser, Wanted list, Calendar, Activity, History,
  Audit, Discover, Import, Settings, first-run Wizard

### ROM sourcing
- **Prowlarr** integration via the Newznab/Torznab API
- **Cardigann-style YAML** community indexers (drop-in YAML files)
- **Federated indexer registry** — browse and one-click install community
  indexers from a configurable JSON registry
- Per-platform Newznab category mapping
- Per-indexer health (success/fail counts, latency, last status)

### Quality + verification
- **No-Intro** + **Redump** dat-file ingestion; SHA-1 verification on import
- Bad-dump detection with operator notification
- Quality profiles (region order, size guards, verified-required, regex
  preferences) per platform category
- Five Trash Guides-style quality presets out of the box

### Auto-grab pipeline
- Background grab-sweep loop with quality-aware release picker
- Configurable retry policy with exponential back-off
- Upgrade path: re-grab when a better edition becomes available
- Manual grab + full per-game override

### Download clients
- Torrent: qBittorrent, Deluge, Transmission, rTorrent / ruTorrent, Flood,
  aria2, Synology Download Station, and a torrent blackhole folder
- Usenet: SABnzbd, NZBGet, and a usenet blackhole folder

### Metadata sources
- IGDB (primary, modern + retro), TheGamesDB (community-maintained retro),
  MobyGames (deepest obscure coverage), ScreenScraper (Europe + arcade/MAME)
- Cover art download + local cache
- Operator-provided keys; absent providers are skipped silently

### Import pipeline
- Hash-verify → quality-score → upgrade-decision → hardlink-organize →
  notify
- Configurable folder/filename templates (No-Intro standard, Retroid Pocket,
  RetroPie, MiSTer, custom) with token-based renaming
- Archive support: stdlib `.zip` and `.tar` always-on; `.7z` (py7zr),
  `.rar` (rarfile + unrar), `.zst` / `.tar.zst` (zstandard) feature-detected
- ROM patching: pure-Python IPS / UPS / BPS apply with optional SHA-1
  verification of patched output
- Optional post-import compression: `chdman` → CHD for disc platforms,
  `DolphinTool` → RVZ for GameCube/Wii (feature-detected, never breaks
  the pipeline)
- Companion files: saves, savestates, cheats, patches, manuals
- Per-game release layer for regional variants + revisions
- Per-game artwork (cover front/back, screenshot, marquee, fanart, logo)

### Operator surface
- **API key + named API keys** with per-key rate limiting
- **Sign-in** with PBKDF2-SHA256 passwords, HMAC-signed session cookies
- **Setup wizard** for first-run config
- **Library audit** with auto-fix (delete orphans, refresh stale sizes)
- **Encrypted backups** (AES-256-GCM, PBKDF2 key, 7-day rotation, optional
  off-host webhook)
- **Notifications**: Discord, Slack, Telegram, ntfy, Gotify, Pushover,
  Pushbullet, Pushsafer, Prowl, Pushcut, Simplepush, Join, Signal, Apprise,
  Notifiarr, email (SMTP, Mailgun, SendGrid), generic webhook and a custom
  script; digest mode for noisy events
- **Sign-in on by default**: a fresh install asks you to create the admin
  account first; optional "not required for local addresses"
- **ES-DE / EmulationStation `gamelist.xml`** written after each import
- **Import lists** from another Arcadarr or any JSON list
- **Real-time updates** via WebSocket pub/sub
- **Prometheus metrics** at `/metrics`
- **Health endpoint** at `/api/system/health`
- **RetroAchievements** integration (read-only progress overlay)
- **Incoming webhook receivers** (HMAC-token authed; built-in actions)
- **Lists import/export** (JSON + CSV; idempotent, dry-run-able)
- **PostgreSQL support** via `ARCADARR_DATABASE_URL`

## Quick start (Docker)

Standalone — just Arcadarr, no companions:

```yaml
# docker-compose.yml
services:
  arcadarr:
    image: ghcr.io/mrjustinstudio/arcadarr:latest
    container_name: arcadarr
    restart: unless-stopped
    ports:
      - "6502:6502"
    environment:
      - TZ=America/New_York
      - PUID=1000            # the user that owns ./data and your ROM folder
      - PGID=1000            # its group
    volumes:
      - ./data:/data
      - /path/to/your/roms:/library
```

```sh
docker compose up -d
```

1. Open `http://localhost:6502`.
2. Create your admin account (a password). Nothing else works until it's set.
3. The setup wizard walks you through the rest: device profile, library
   folder, dat files, metadata keys, indexers and download client.

The image files ROMs into `/library` (`ARCADARR_LIBRARY_DIR`), so mount your
ROM folder there. It runs as `PUID:PGID`; set them to the owner of your data
and ROM folders (`id your-user` shows them). `PUID=0` keeps it running as root.

**Full stack** with Prowlarr + qBittorrent (and optional Postgres) wired
up out of the box: copy [`docker-compose.example.yml`](docker-compose.example.yml)
into a fresh directory as `docker-compose.yml`. The file's header walks
through the post-boot wire-up (which API key goes where, etc.).

> Port **6502** is a nod to the MOS Technology 6502 — the chip that powered
> the NES (Ricoh 2A03), Atari 2600 (6507), Commodore 64, and Apple II. It
> also avoids collision with Radarr (7878), Sonarr (8989), and Prowlarr (9696).

## Quick start (dev)

```sh
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
arcadarr                  # serves on :6502

# Frontend
cd frontend
npm install
npm run dev               # :5173, proxies /api to :6502
```

## Configuration

Everything else is set in the web app. Environment variables:

| Variable | Default | What it does |
|---|---|---|
| `ARCADARR_DATA_DIR` | `/data` in Docker, `./data` otherwise | Database, dat files, covers, backups |
| `ARCADARR_LIBRARY_DIR` | `/library` in Docker, unset otherwise | Where ROMs are filed. Without Docker you can pick it in the setup wizard instead |
| `PUID` / `PGID` | `1000` / `1000` | Docker only: the user and group Arcadarr runs as |
| `UMASK` | `022` | Docker only: permissions of new files |
| `TZ` | `UTC` | Time zone |
| `ARCADARR_PORT` | `6502` | Web port |
| `ARCADARR_TRUSTED_PROXIES` | `127.0.0.1` | Reverse proxies whose `X-Forwarded-For` is believed |
| `ARCADARR_DATABASE_URL` | unset (SQLite) | PostgreSQL instead of SQLite |
| `ARCADARR_FEDERATION_REGISTRY_URL` | unset | A community-indexers registry to browse |

Inside the data folder:

- `arcadarr.db` — SQLite database (or use `ARCADARR_DATABASE_URL` for
  Postgres)
- `dats/` — drop No-Intro and Redump dat files here
- `indexers/` — Cardigann-style YAML indexer definitions
- `covers/` — local cover art cache
- `companions/` — saves, cheats, patches per game
- `artwork/` — extra artwork per game
- `backups/` — automated SQLite backups

## Distribution

Tags `vX.Y.Z` trigger `release.yml`, which first runs the full test suite
and checks the tag matches the version, then publishes:

- **Docker** multi-arch (linux/amd64 + linux/arm64) at
  `ghcr.io/mrjustinstudio/arcadarr`
- **Python sdist and wheel** as release assets, with the web app built in
  (`pipx install` works; PyPI optional)
- **Helm chart** to `gh-pages` (`helm repo add arcadarr ...`)
- **Homebrew tap** (experimental): synced once the tap repo exists
- **Umbrel / CasaOS / Unraid** app manifests as release assets

`scripts/verify-release.sh` confirms reachability of every artifact after a
release.

## Architecture

See `CLAUDE.md` for the full design brief. Short version:

- **Backend:** Python 3.11+ · FastAPI · SQLAlchemy 2.0 · SQLite (default)
  or Postgres (`ARCADARR_DATABASE_URL`)
- **Frontend:** Vite · React · Tailwind CSS · six-theme system
- **Background:** eight asyncio loops (queue_watcher, grab_sweep, discovery,
  rescan, backup, library_audit, digest, dat_fetcher), all tunable and
  manually triggerable

Pluggable layers (each with a `Protocol` + a registry) for metadata
providers, indexers, download clients, and notification channels. Arcadarr
remains useful with any combination of integrations absent.

## Documentation

- `CLAUDE.md` — full design brief
- `BACKLOG.md` — what's planned next
- `CHANGELOG.md` — release-by-release history
- `CONTRIBUTING.md` — how to run tests, file PRs
- `SECURITY.md` — how to report vulnerabilities
- `docs/` — operator-facing reference:
  - [Architecture](docs/architecture.md)
  - [Auth](docs/auth.md)
  - [API for outside apps (OpenAPI)](docs/openapi.json), regenerated with `scripts/export-openapi.sh`
  - [Backup](docs/backup.md)
  - [Recommendations (quality profiles + indexer cookbook)](docs/recommendations.md)
  - Setup guides:
    - [Retroid Pocket](docs/setup-guides/retroid-pocket.md)
    - [MiSTer FPGA](docs/setup-guides/mister.md)
    - [RetroPie / Batocera / EmulationStation](docs/setup-guides/retropie.md)
    - [Steam Deck (EmuDeck)](docs/setup-guides/steam-deck.md)

## Getting help

- Questions, bugs and ideas: [GitHub issues](https://github.com/mrjustinstudio/arcadarr/issues)
  (search first; the bug template asks for the version from Settings > About).
- Security problems: see [SECURITY.md](SECURITY.md). Please don't open a
  public issue.
- Forgot the password: run `arcadarr reset-auth` on the host (in Docker:
  `docker exec -it -u "$PUID:$PGID" arcadarr arcadarr reset-auth`, with your
  PUID and PGID), then create the account again. Sign-in stays on.

## License

GPL-3.0-or-later. See LICENSE. Bundled fonts and libraries keep their own
licenses; see [THIRD_PARTY.md](THIRD_PARTY.md).

## Acknowledgements

- The *arr ecosystem (Sonarr / Radarr / Prowlarr / Lidarr / Readarr) for the
  UX patterns this project deliberately mirrors
- **No-Intro** and **Redump** for the dat-file standard that makes
  hash verification tractable
- **IGDB**, **TheGamesDB**, **MobyGames**, and **ScreenScraper** for the
  metadata that makes browsing a ROM library feel like a real library.
  Game data and box art come from them at run time, with your own keys;
  none of it ships with Arcadarr
