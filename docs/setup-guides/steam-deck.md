# Steam Deck setup

Tested with **EmuDeck** on SteamOS 3.5+. Should also apply to Bazzite,
Holo-ISO, and other SteamOS-derivatives.

## TL;DR

1. Install **EmuDeck** in Desktop Mode and run its setup at least
   once.
2. Wizard: pick **RetroPie / EmulationStation** as the device profile
   (EmuDeck's ES-DE is ES-shaped under the hood).
3. Set library root to EmuDeck's roms directory (default:
   `/run/media/<user>/<sd-card>/Emulation/roms` on the SD, or
   `~/Emulation/roms` on internal storage).
4. Enable platforms.
5. Open ES-DE → top menu → Application Settings → Refresh Game List.

## Where the library lives

EmuDeck offers two storage modes:

| Mode | Library path | When to pick |
|---|---|---|
| Internal NVMe | `~/Emulation/roms/` | Small libraries, fastest load |
| SD card | `/run/media/deck/<label>/Emulation/roms/` | Big libraries, hot-swap between Decks |

**Recommendation**: SD card. Steam-Deck-friendly cards (256 GB+) are
cheap and the OLED Deck reads them at 100 MB/s+, which is fine for
PS2 / GameCube. Plus you can swap a curated 32 GB card with just the
games you'll play on a trip vs. a 1 TB "everything" card at home.

## Folder layout

EmuDeck uses ES-DE's lowercase short names (`snes`, `psx`, `n64`,
etc.). Same as the [RetroPie guide](retropie.md) — see the platform
override table there.

The `retropie` profile template (`{platform_folder}/{title}{ext}`)
matches what ES-DE expects.

```
~/Emulation/roms/
├── snes/
│   ├── Chrono Trigger.sfc
│   └── Super Mario World.sfc
├── psx/
│   ├── Castlevania - Symphony of the Night.chd
│   └── Crash Bandicoot.chd
└── gamecube/
    ├── Metroid Prime.rvz
    └── Super Mario Sunshine.rvz
```

## Mounting Arcadarr's library

If Arcadarr runs on a separate host (typical NAS / home-lab setup),
the Deck needs a way to see the same library:

### Option A — sync to local SD (recommended)

```sh
# On the Deck (Konsole, Desktop Mode):
rsync -av \
  arcadarr.local:/var/lib/arcadarr/library/ \
  /run/media/deck/<sd-label>/Emulation/roms/
```

This only adds and updates files: it never removes anything. A file already
there with the same name, in the same folder, as one in the library is
replaced by the library's copy.

Run this manually or as a Konsole script bound to a Steam shortcut.
The Deck plays from local SD reads — no network dependency in
Gaming Mode.

### Option B — direct mount via SMB

EmuDeck supports CIFS mounts. In Desktop Mode:

```sh
mkdir -p ~/Emulation/roms_remote
sudo mount -t cifs //arcadarr.local/library ~/Emulation/roms_remote \
  -o username=<user>,uid=$(id -u),gid=$(id -g)
```

Repoint EmuDeck → ROMs Path to `~/Emulation/roms_remote`. Slower
than local SD; the Deck will load PS2 ISOs over WiFi if your AP
is fast enough, but boot times suffer.

### Option C — run Arcadarr on the Deck itself

The Deck has Docker via Distrobox / Podman. Arcadarr's container
runs comfortably on its 16 GB RAM but isn't worth the hassle —
sync from a NAS instead.

## Recommended platforms

Steam Deck is powerful — most things up through PS2 / GameCube /
Wii play at full speed:

- Full speed: NES, SNES, Genesis, GBA, GB / GBC, NDS, N64, PSX,
  Saturn, Dreamcast, PSP, GameCube, Wii
- Playable but variable: PS2 (most), Wii U (some), 3DS (most),
  Switch (an ever-changing list)
- Skip: PS3, Xbox 360 (don't bother)

Toggle in the wizard's Platforms step.

## Compression (very useful here)

The Deck's SD card reads from any modern format. Two big wins for
storage:

- **CHD** for PSX / Saturn / Dreamcast / PSP / 3DO — `chdman` on
  the Arcadarr host does this automatically when enabled in the
  wizard's Quality Profiles → CHD compression.
- **RVZ** for GameCube / Wii — `DolphinTool` on the host. Cuts a
  Wii disc from 4.7 GB → ~1.5 GB.

Arcadarr does the conversion *before* the file lands in your
library, so the Deck only ever sees the compressed format.

## Steam shortcut (Gaming Mode)

EmuDeck creates Steam shortcuts for ES-DE and individual games via
"Steam ROM Manager" (SRM). Run SRM after a sync to refresh the
shortcuts. There's no automatic hand-off from Arcadarr to SRM yet
(open backlog item).

## Common gotchas

- **EmuDeck folder names matter.** EmuDeck and ES-DE both expect
  specific lowercase short names. If you've previously renamed
  `Platform.folder_name` to anything other than the canonical
  short name, ES-DE won't see those games.
- **ROM file extensions.** Some EmuDeck cores reject `.7z` or
  `.zip` (e.g. PSP wants `.iso` / `.cso` / `.chd`). Run the audit
  to spot misnamed files.
- **Autosave conflicts.** RetroArch's autosave on the Deck will
  overwrite a `.sav` you uploaded as a Companion file. Disable
  autosave per-core if you're managing saves through Arcadarr.
- **Cloud save with Steam.** Steam's cloud sync does *not* cover
  EmuDeck's emulator saves — they live outside the Steam library.
  Sync them yourself (Syncthing is popular).

## Cross-references

- [setup-guides/retropie.md](retropie.md) — sister doc for ES-DE
- Project root README — top-level overview
