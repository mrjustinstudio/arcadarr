# Arcadarr docs

Living documentation for operators. The repo's `README.md` covers the
project overview and quick-start; this directory is for everything
that's longer than a few paragraphs.

## Setup guides

Device-specific walk-throughs that show, in order:

1. Which Arcadarr device-profile preset to pick in the wizard.
2. How to mount your library so the device sees the same paths.
3. Which platforms are typically worth enabling.
4. Common gotchas — naming, .gamelist.xml, BIOS files, etc.

| Device | Use this preset | Guide |
|---|---|---|
| Retroid Pocket (RP4 / RP5 / RPMini) | `retroid-pocket` | [setup-guides/retroid-pocket.md](setup-guides/retroid-pocket.md) |
| MiSTer FPGA | `mister` | [setup-guides/mister.md](setup-guides/mister.md) |
| RetroPie / Batocera / EmulationStation-based | `retropie` | [setup-guides/retropie.md](setup-guides/retropie.md) |
| Steam Deck (EmuDeck) | `retropie` (with notes) | [setup-guides/steam-deck.md](setup-guides/steam-deck.md) |
| Anything else | `custom` | (no guide; tweak templates yourself) |

## What a "device profile" actually does

Picking a profile in the **Setup wizard** sets one runtime config key:

```
library.template = "{platform_folder}/{title} ({year}) [{region}]{ext}"
```

…or whichever template the profile defines. From that point on, every
import calls `organize/rename.py::render_path()` with that template,
so your ROMs land in the layout the device expects.

You can override the template at any time in **Settings → Maintenance
→ Library template** — picking a profile is *just* a one-click
shortcut for setting it. There's nothing magical or irreversible
about a profile.

The five built-in profiles, with their templates:

| Profile id | Template |
|---|---|
| `no-intro` | `{platform_folder}/{title} ({year}) [{region}]{ext}` |
| `retroid-pocket` | `{platform_folder}/{title}{ext}` |
| `retropie` | `{platform_folder}/{title}{ext}` |
| `mister` | `{platform_folder}/{title}{ext}` |
| `custom` | (none — leaves whatever you had set) |

### Available template tokens

`render_path()` expands these:

- `{platform_folder}` — the platform's `folder_name` field. Default
  values follow the **No-Intro** convention (e.g.
  `Nintendo - Super Nintendo Entertainment System`); rename in
  Settings → Platforms if your device wants something different.
- `{title}` — the game title.
- `{year}` — release year (skipped if unknown).
- `{region}` — region code (USA / Europe / Japan / World).
- `{revision}` — revision string (e.g. `Rev A`, `v1.1`).
- `{publisher}`, `{developer}`.
- `{verification}` — `verified-nointro`, `verified-redump`, or
  empty for unverified. Useful when you want a `verified-only`
  subfolder.
- `{ext}` — the source ROM's extension, leading dot included.

Bad templates (unknown tokens) fall back to the safe default rather
than crashing the import pipeline.

## Other doc topics

These don't exist yet but live here when they do:

- [`architecture.md`](architecture.md) — eight background loops, the
  pluggable provider Protocols, the Setting key/value store, etc.
- [`auth.md`](auth.md) — people and roles (Admin, User), how forms-auth + named API keys + rate
  limiting fit together, recovery via `arcadarr reset-auth`.
- [`backup.md`](backup.md) — encrypted-backup format, decrypt script,
  restore workflow.
- [`recommendations.md`](recommendations.md) — Trash Guides-style
  cookbook for quality profiles + indexer settings.
- [`moving-over.md`](moving-over.md) — moving over from ES-DE, LaunchBox
  or RomM, and saving your things to leave.
- [`migrating-to-postgres.md`](migrating-to-postgres.md) — using
  PostgreSQL: a new install, moving an existing one with `migrate-db`,
  backing it up with `pg_dump`, and going back to SQLite.

PRs welcome — see the project root's `CONTRIBUTING.md`.
