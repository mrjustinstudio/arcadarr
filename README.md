# Arcadarr

An *arr-style ROM library manager for retro games. Does for ROMs what
Radarr/Sonarr do for movies and TV: monitors wanted titles, sources ROMs from
configured indexers, verifies downloads against No-Intro/Redump hash databases,
organizes files into a configurable folder structure, and surfaces everything
through a polished web UI.

The name is a nod to the *arr ecosystem's pirate heritage — "arr" is pirate
speak — combined with "arcade".

> **Status:** 0.11.1 is the current release (0.11.0 was the first public
> release); main is 0.12.0-beta.3, the next beta. Expect rough edges and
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
- Several library folders (another drive or NAS), each with free space and an
  online check; pick a folder per system or per game; read-only folders are
  never written to, and an offline one never makes games count as missing
- Five languages: English, Español, Français, Deutsch and Português (Brasil),
  picked per person in the account menu. The translations are machine-made;
  [TRANSLATING.md](TRANSLATING.md) says how to help fix them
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
- **People and roles** (Settings > Users): several people sign in, each as an
  Admin (everything) or a User (browses the library, Wanted and History;
  changes nothing and sees no file paths or download links)
- **Setup wizard** for first-run config
- **New version notice**: a daily, anonymous look at the latest release
  (never pre-releases), with a switch in Settings > About to turn it off;
  System > Updates shows each version's notes and how to update
- **Library audit** with auto-fix (delete orphans, refresh stale sizes)
- **Backups and restore** in System > Backups: list, back up now, download,
  delete, and restore from a listed backup or an uploaded file (a fresh
  backup is always taken first). Optional encryption (AES-256-GCM, PBKDF2
  key), 7-backup rotation, off-host webhook, and `arcadarr restore` on the
  command line. A backup contains your keys and passwords: keep it private.
  See [docs/backup.md](docs/backup.md).
- **Notifications**: Discord, Slack, Telegram, ntfy, Gotify, Pushover,
  Pushbullet, Pushsafer, Prowl, Pushcut, Simplepush, Join, Signal, Apprise,
  Notifiarr, email (SMTP, Mailgun, SendGrid), generic webhook and a custom
  script; digest mode for noisy events
- **Sign-in on by default**: a fresh install asks you to create the admin
  account first; optional "not required for local addresses"
- **ES-DE / EmulationStation `gamelist.xml`** written after each import
- **Import lists** from another Arcadarr or any JSON list
- **Move from ES-DE, LaunchBox or RomM**: games, files, favourites,
  collections and play counts, with a preview first. See
  [docs/moving-over.md](docs/moving-over.md)
- **Real-time updates** via WebSocket pub/sub
- **Prometheus metrics** at `/metrics`
- **Links to a game** (for Requestarr, dashboards, bookmarks):
  `/games?platform=<slug>&q=<title>` opens the game when exactly one title
  on that system matches (case, punctuation and a leading "The" ignored),
  otherwise the filtered list. The search and the open game stay in the
  address (`?q=`, `?game=<id>`), so a page can be shared or reloaded.
- **Health endpoint** at `/api/system/health`
- **Covers through Arcadarr**: pages show covers from the metadata sites
  via `/api/covers`, so the browser loads pictures only from Arcadarr and
  the sites never see who looks at what; strict security headers (no inline
  scripts or styles, kept apart from other sites)
- **RetroAchievements** integration (read-only progress overlay)
- **Incoming webhook receivers** (HMAC-token authed; built-in actions)
- **Lists import/export** (JSON + CSV; idempotent, dry-run-able)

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
      # - ARCADARR_LIBRARY_ORGANIZE=false   # for a read-only library (:ro below)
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
ROM folder there. More folders (another drive or NAS) can be mounted anywhere,
say `/roms2`, and added in Settings > Library Folders; one can be read-only. It runs as `PUID:PGID`; set them to the owner of your data
and ROM folders (`id your-user` shows them). `PUID=0` keeps it running as root.

**Full stack** with Prowlarr + qBittorrent wired
up out of the box: copy [`docker-compose.example.yml`](docker-compose.example.yml)
into a fresh directory as `docker-compose.yml`. The file's header walks
through the post-boot wire-up (which API key goes where, etc.).

> Port **6502** is a nod to the MOS Technology 6502 — the chip that powered
> the NES (Ricoh 2A03), Atari 2600 (6507), Commodore 64, and Apple II. It
> also avoids collision with Radarr (7878), Sonarr (8989), and Prowlarr (9696).

## Updating

Arcadarr never updates itself. When a new version is out, a banner says so
and **System > Updates** shows what changed in each version. To update:

1. Open a terminal in the folder with your `docker-compose.yml`.
2. Run `docker compose pull arcadarr`.
3. Run `docker compose up -d arcadarr`.

On Unraid, Synology, TrueNAS or CasaOS, update the container from their
app instead. Arcadarr backs up its database by itself before a new version
changes it (see [docs/backup.md](docs/backup.md)); on PostgreSQL, back it up
with `pg_dump` first.

**Which tag:** `:latest` is the newest full release. `:0` or `:0.11` stays on
that line's newest fix, and `0.11.1` stays put. `:beta` is the newest of all,
betas included. Image tags have no "v".

**Check a download (optional):** from the next release on, every full
release's image is signed and lists the packages inside it (a beta's too,
unless its notes say "Not signed"). With the GitHub CLI, signed in
(`gh auth login`):
`gh attestation verify oci://ghcr.io/mrjustinstudio/arcadarr:<version> --owner mrjustinstudio`.
The release page has the parts list (SBOM) as a file for each kind of
computer.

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

## What Arcadarr connects to

Arcadarr runs on your own server and sends nothing to its makers: no accounts,
no analytics, no tracking. It contacts other services only when you set them
up, and only these:

- **Metadata sites** you give a key for: IGDB (signing in through Twitch),
  TheGamesDB, MobyGames and ScreenScraper, for game details and box art.
  Covers are fetched by Arcadarr, so your browser never visits these sites.
- **Your indexers**: Prowlarr, or the sites in indexer files you add.
- **Your download clients**: qBittorrent, Deluge, Transmission, SABnzbd and
  the others you add.
- **Notification channels** you turn on: Discord, Telegram, ntfy, Pushover,
  email and the rest, each at the address you give.
- **Addresses you type in**: dat files to fetch, import lists, another
  Arcadarr's list, the federated indexer registry, the backup webhook,
  RetroAchievements with your key.
- **New version check**: once a day, an anonymous look at the latest release
  on GitHub (`api.github.com`), never pre-releases; System > Updates asks for
  the release notes the same way when you open it. Turn it off in
  Settings > About.

A key or password you saved is only ever sent to the address it was saved
with: change the address and Arcadarr asks for it again.

## Configuration

Everything else is set in the web app. Environment variables:

| Variable | Default | What it does |
|---|---|---|
| `ARCADARR_DATA_DIR` | `/data` in Docker; otherwise a per-user folder (see below) | Database, dat files, covers, backups |
| `ARCADARR_LIBRARY_DIR` | `/library` in Docker, unset otherwise | Where ROMs are filed. Without Docker you can pick it in the setup wizard instead |
| `ARCADARR_LIBRARY_ORGANIZE` | unset (the setting decides; on by default) | `true`/`false`: file imports into the library folder. `false` for a read-only, in-place library (e.g. mounted `:ro`). Wins over Settings > Maintenance, which then shows it's set by the environment |
| `PUID` / `PGID` | `1000` / `1000` | Docker only: the user and group Arcadarr runs as |
| `UMASK` | `022` | Docker only: permissions of new files |
| `TZ` | `UTC` | Time zone |
| `ARCADARR_PORT` | `6502` | Web port |
| `ARCADARR_URL_BASE` | unset (the root) | Serve under a sub-path behind a reverse proxy, e.g. `/arcadarr`. Also in Settings > General; see [docs/auth.md](docs/auth.md#under-a-sub-path-url-base) |
| `ARCADARR_TRUSTED_PROXIES` | `127.0.0.1` | Reverse proxies whose `X-Forwarded-For` is believed |
| `ARCADARR_DATABASE_URL` | unset (SQLite) | A PostgreSQL database instead, e.g. `postgresql+psycopg://arcadarr:<password>@db:5432/arcadarr`. New, and not yet run by hand on a real install; Arcadarr doesn't back it up. See [docs/migrating-to-postgres.md](docs/migrating-to-postgres.md) |
| `ARCADARR_FEDERATION_REGISTRY_URL` | unset | A community-indexers registry to browse |
| `ARCADARR_IN_CONTAINER` | unset (found by itself in Docker and Podman) | `true` if Arcadarr runs under something that starts it again when it stops (another container system, or a service with Restart=always). The account menu then offers Restart only, not Shut down |

Without `ARCADARR_DATA_DIR` (a pip or pipx install), the data folder is:

- Linux: `~/.local/share/arcadarr` (or `$XDG_DATA_HOME/arcadarr`)
- macOS: `~/Library/Application Support/Arcadarr`
- Windows: `%LOCALAPPDATA%\Arcadarr`

An older install that has `./data/arcadarr.db` in the folder Arcadarr
starts from keeps using it, and System > Status shows a notice: set
`ARCADARR_DATA_DIR` to that folder, or move it to the folder above.
Docker, Helm, Homebrew and the app-store packages set `ARCADARR_DATA_DIR`
themselves, so nothing changes for them.

Inside the data folder:

- `arcadarr.db` — the SQLite database
- `dats/` — drop No-Intro and Redump dat files here
- `indexers/` — Cardigann-style YAML indexer definitions
- `covers/` — local cover art cache
- `companions/` — saves, cheats, patches per game
- `artwork/` — extra artwork per game
- `backups/` — automated SQLite backups

## Distribution

Tags `vX.Y.Z` (or `vX.Y.Z-beta.N`) on main in the public repository trigger
`release.yml`, which first checks the tag matches the version and runs the
full test suite, then publishes:

- **Docker** multi-arch (linux/amd64 + linux/arm64) at
  `ghcr.io/mrjustinstudio/arcadarr`, signed, with a build record and a parts
  list (SBOM); image tags as in *Which tag* above
- **Python sdist and wheel** as release assets, with the web app built in
  (`pipx install` works; PyPI optional)
- **Helm chart** to `gh-pages` (`helm repo add arcadarr ...`)
- **Homebrew tap** (experimental): synced once the tap repo exists
- **Umbrel / CasaOS / Unraid** app manifests as release assets

`scripts/verify-release.sh` confirms reachability of every artifact after a
release.

## Architecture

See `CLAUDE.md` for the full design brief. Short version:

- **Backend:** Python 3.11+ · FastAPI · SQLAlchemy 2.0 · SQLite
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
  PUID and PGID), then set a new password on the sign-in page. It resets the
  first admin; add `--name NAME` for another admin. Everyone else keeps
  their password, and sign-in stays on.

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
