# Arcadarr

An *arr-style ROM library manager for retro games — does for ROMs what
Radarr / Sonarr / Prowlarr / Lidarr do for movies, TV, indexers, and
music.

This is the Python package. The full project — frontend, Docker
images, Helm chart, Homebrew formula, Umbrel / CasaOS / Unraid app
manifests, and the operator-facing screenshots and setup guides —
lives at:

> **https://github.com/mrjustinstudio/arcadarr**

## Features at a glance

- 50+ seeded retro systems (NES → PS2, GameCube/Wii, GBA/DS, arcade,
  home computers)
- IGDB / TheGamesDB / MobyGames / ScreenScraper metadata providers
- Prowlarr + Cardigann YAML indexer registries with federated browsing
- 11 download clients: qBittorrent, Deluge, Transmission, rTorrent, Flood,
  aria2, Download Station, SABnzbd, NZBGet and two blackhole folders
- No-Intro / Redump dat-file verification with bad-dump detection
- ROM patching (IPS / UPS / BPS), archive extraction, optional CHD /
  RVZ post-import compression
- Quality profiles, retry policy, per-indexer health, audit + auto-fix
- Encrypted SQLite backups + optional off-host webhook
- WebSocket real-time UI updates, Prometheus `/metrics`, PWA
- Sign-in on by default, API key + named keys, per-key rate limiting
- Postgres support via `ARCADARR_DATABASE_URL`
- CLI: `arcadarr add`, `arcadarr backup`, `arcadarr platforms`,
  `arcadarr migrate-db`, etc.

## Install

```sh
pip install arcadarr
arcadarr            # serves on :6502
```

Or use the multi-arch Docker image:

```sh
docker run -d \
  -p 6502:6502 \
  -v ./data:/data \
  -e ARCADARR_DATA_DIR=/data \
  ghcr.io/mrjustinstudio/arcadarr:latest
```

Open `http://localhost:6502` and walk through the first-run wizard.

## License

GPL-3.0-or-later. See LICENSE.
