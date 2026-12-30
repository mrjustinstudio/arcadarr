# MiSTer FPGA setup

For the **MiSTer** project — Cyclone V FPGA running on a DE10-Nano
with the SDRAM module + I/O Board.

## TL;DR

1. Wizard: pick **MiSTer FPGA** as the device profile.
2. Set library root to wherever your MiSTer SD card mounts (or to
   the rsync source for it).
3. Enable the platforms your cores cover.
4. Audit; sync to the SD card.

## Per-core folder layout

MiSTer uses **per-core folders** under `/media/fat/games/`. The core
name is precise — `NES`, `SNES`, `Genesis`, `Megadrive`, etc. —
and **case-sensitive** on the FAT filesystem.

The wizard's `mister` profile uses the same `{platform_folder}/{title}{ext}`
shape as the Retroid profile, but you'll typically rename
`Platform.folder_name` to match MiSTer's expected core name. From
**Settings → Platforms**, change folder_name from
e.g. `Nintendo - Super Nintendo Entertainment System` →
`SNES`.

| Default folder_name | MiSTer expects |
|---|---|
| `Nintendo - Nintendo Entertainment System` | `NES` |
| `Nintendo - Super Nintendo Entertainment System` | `SNES` |
| `Nintendo - Nintendo 64` | `N64` |
| `Sega - Mega Drive - Genesis` | `Genesis` *or* `Megadrive` |
| `Sega - Master System - Mark III` | `SMS` |
| `Sega - Game Gear` | `GameGear` |
| `NEC - PC Engine - TurboGrafx 16` | `TGFX16` |
| `Atari - 2600` | `ATARI2600` |
| `Atari - 7800` | `ATARI7800` |
| `Atari - Lynx` | `Lynx` |
| `SNK - Neo Geo` | `NEOGEO` |
| `Commodore - 64` | `C64` |
| `Sinclair - ZX Spectrum` | `ZX-Spectrum` |
| `Coleco - ColecoVision` | `Coleco` |
| `MSX` | `MSX` |
| `Sony - PlayStation` | `PSX` |

The list above is non-exhaustive; check
`/media/fat/games/<core>/` on your MiSTer for the canonical name
each core uses.

## Filename conventions

MiSTer cores are case-sensitive but otherwise forgiving — flat
`{title}{ext}` is fine. The mister profile uses that.

For arcade cores (MAME, Neo Geo MVS), keep the original
`<setname>.zip` filename — the cores look up internal labels.
**Don't** rename arcade ROMs to "human" titles. Arcadarr already
treats `.zip` as a ROM extension for the arcade platform, so they
pass through the importer untouched.

## Recommended platforms

Strong MiSTer support (mature, near-100% compatible cores):

- 8-bit: NES, SMS, Atari 2600 / 5200 / 7800, ColecoVision, MSX,
  ZX Spectrum, Apple II, Commodore 64, BBC Micro
- 16-bit: SNES, Genesis / Mega Drive, PC Engine / TurboGrafx-16,
  Neo Geo (AES + MVS), Game Gear
- Handhelds: Game Boy, GBC, Lynx, WonderSwan
- Arcade: MAME, Neo Geo CD

Partial / WIP cores:

- N64 (works for many titles, slow on some)
- PSX (works, expansion-heavy)
- 32X
- Saturn (very experimental as of mid-2024)

Not yet on MiSTer — disable in the wizard's Platforms step:

- GameCube, Wii, Wii U, Switch, PS2 / PSP / PS3, Xbox*, Dreamcast
  (use a different device for these)

## BIOS files

MiSTer cores need a BIOS subset. Arcadarr **doesn't** distribute
BIOS files — drop them on the SD card under each core's expected
location (e.g. `/media/fat/games/PSX/boot.rom`). The importer's
**Companion files** panel can hold per-game BIOS variants if you
have them; copy to the SD card by hand.

## Sync workflow

The MiSTer's SD card is the canonical store. Pick one:

### rsync from the Arcadarr host

```sh
# Run from the Arcadarr host:
rsync -av /var/lib/arcadarr/library/ \
  mister.local:/media/fat/games/
```

This only adds and updates files: it never removes anything. A file already
there with the same name, in the same folder, as one in the library is
replaced by the library's copy.

Arcadarr's flat folder layout makes the diff small. Schedule via
cron or just run before play sessions.

### Network mount (Samba / NFS)

If your MiSTer setup has the network add-on, mount the Arcadarr
library directly. Slower than local SD reads but no sync needed.
Edit `MiSTer.ini` to add the share; restart.

## Common gotchas

- **Megadrive vs Genesis** — both folder names work depending on
  your update_all profile. Pick one and stick with it.
- **Arcade `.zip` mismatch** — MiSTer's arcade core uses an MRA
  (Manifest of ROMs / Audio) layer on top of MAME. The MRA file
  references a specific `.zip` name; rename mismatches break it.
  Easiest path: install your MRA pack from the official
  MiSTer distro repo, then put Arcadarr's arcade `.zip`s next to
  the MRAs.
- **No auto-launch from Arcadarr** — the MiSTer scrapes its own
  metadata and runs games via its OSD. Arcadarr's job ends when
  the file lands on the SD card.

## Cross-references

- Project root README — top-level overview
- `setup-guides/retropie.md` — also EmulationStation-shaped
