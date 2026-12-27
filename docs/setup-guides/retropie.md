# RetroPie / Batocera / EmulationStation setup

For any **EmulationStation-based** front-end:

- **RetroPie** (Raspberry Pi)
- **Batocera** (any x86 box, plus various ARM SBCs)
- **Recalbox** (Pi + x86)
- **Lakka**
- A self-hosted ES-DE install on a regular Linux desktop

EmuDeck on Steam Deck is also ES-DE-shaped — see
[steam-deck.md](steam-deck.md) for Deck-specific bits.

## TL;DR

1. Wizard: pick **RetroPie / EmulationStation** as the device profile.
2. Set library root to `/home/pi/RetroPie/roms` (RetroPie) or
   `/userdata/roms` (Batocera) or wherever ES scrapes from.
3. Enable platforms.
4. Done — ES scans on next reboot or via "Restart EmulationStation"
   from the menu.

## Folder layout

ES expects per-system subfolders with **lowercase short names**
(`nes`, `snes`, `n64`, `psx`, `gba`, etc.). The default
`Platform.folder_name` strings are No-Intro-style; override them in
**Settings → Platforms** to match ES.

| Default folder_name | ES expects |
|---|---|
| `Nintendo - Nintendo Entertainment System` | `nes` |
| `Nintendo - Super Nintendo Entertainment System` | `snes` |
| `Nintendo - Nintendo 64` | `n64` |
| `Nintendo - Game Boy Advance` | `gba` |
| `Nintendo - Game Boy / Color` | `gb` / `gbc` |
| `Sega - Mega Drive - Genesis` | `megadrive` (Batocera) / `genesis` (RetroPie) |
| `Sega - Master System - Mark III` | `mastersystem` |
| `Sony - PlayStation` | `psx` |
| `Sony - PlayStation Portable` | `psp` |
| `MAME` | `mame` (or `arcade`) |

ES variants disagree about a few — `genesis` vs `megadrive` is the
classic one. RetroPie ships both as aliases; Batocera prefers
`megadrive`. Pick whichever your install uses; you can always rename
later without touching ROMs.

## Filename + scraper notes

The `retropie` template is `{platform_folder}/{title}{ext}` — flat,
with the game title in the filename. ES's built-in scrapers
(ScreenScraper, TheGamesDB) use the filename as the search key, so
keep titles human-readable.

EmulationStation also reads a per-folder **`gamelist.xml`** with
already-scraped metadata. Arcadarr **doesn't** write to this file —
you let ES scrape on its own, or you point it at the cover art
Arcadarr stored under `$ARCADARR_DATA_DIR/covers/<game_id>/`.

If you want the *Arcadarr* metadata (descriptions, release dates,
publishers, ratings) to appear in ES without re-scraping, you can
script a `gamelist.xml` exporter — there's an open backlog item
for a built-in one, but for now it's a custom Bash + the
`/api/games?platform_slug=<slug>` endpoint.

## Recommended platforms

RetroPie covers nearly everything up through ~PS1. Set the wizard's
Platforms step accordingly:

| Front-end / device | Recommended |
|---|---|
| Pi 3 / Pi 4 RetroPie | NES, SNES, Genesis, GB / GBC / GBA, N64 (Pi 4), PS1, MAME 2003-Plus |
| Pi 5 / x86 Batocera | All of the above + Saturn, Dreamcast, PSP, Neo Geo CD, GameCube |
| Recalbox on Pi 4 | Same as Pi 4 RetroPie list |

Disable platforms the box doesn't run — there's no sense having ES
hide a "PS2" folder with broken pcsx2 emulation.

## BIOS files

ES front-ends keep BIOS files in `BIOS/` (RetroPie) or
`/userdata/bios/` (Batocera). Arcadarr stores per-game BIOS variants
under the **Companion files** panel; copy the canonical disc-system
BIOS files (e.g. PSX `scph1001.bin`) to the front-end's expected
location yourself. Arcadarr never bundles BIOS.

## ES integration tips

### Quick refresh

After dropping new ROMs, restart EmulationStation rather than
rebooting. RetroPie: ES menu → Quit → Restart Emulationstation.
Batocera: ES menu → Restart system services.

### Per-platform launch arguments

These are owned by the front-end, not Arcadarr. Edit
`/opt/retropie/configs/<system>/retroarch.cfg` (RetroPie) or
`batocera.conf` (Batocera).

### Save sync

ES writes saves under `<system>/.saves/` or `<userdata>/saves/`.
Arcadarr's Companion files panel can store backups; use rsync to
push to the device on a schedule.

## Common gotchas

- **`(USA)` / `(Europe)` suffixes in filenames** confuse some ES
  scrapers. The `retropie` template strips region info from the
  filename. Drop it back in if your scraper handles it well.
- **`.cue/.bin` vs `.chd`** — most ES front-ends auto-detect both.
  CHD takes ~40 % less space; enable in Quality Profiles if your
  emulator core supports it.
- **MAME romset version drift** — ES's MAME core defaults to
  whatever the front-end shipped (often 2003-Plus or 2010).
  Indexers usually distribute "current" sets. Use
  Settings → Quality → reject_regex to filter out releases
  tagged for a different MAME version than your core.

## Cross-references

- Project root README — top-level overview
- `setup-guides/steam-deck.md` — EmuDeck builds on this
- `setup-guides/mister.md` — for FPGA users on similar platforms
