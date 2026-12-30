# Retroid Pocket setup

Tested with **RP4 Pro** and **RP5**; should also work for RPMini and
RP2S+.

## TL;DR

1. Wizard: pick **Retroid Pocket** as the device profile.
2. Set your library root to wherever the device will mount it (NFS,
   SMB, or rsync target).
3. Enable the platforms your device runs.
4. Done — auto-grab → import → your library appears with the layout
   Retroid's front-ends expect.

## Recommended folder layout

Retroid's bundled front-ends (Daijisho, ES-DE, ESide) are forgiving.
Anything under `{platform_folder}/{title}{ext}` works. The
`retroid-pocket` profile sets exactly that.

```
/library/
├── Nintendo - Game Boy Advance/
│   ├── Castlevania - Aria of Sorrow.gba
│   ├── Mario Kart - Super Circuit.gba
│   └── ...
├── Nintendo - Nintendo 64/
│   ├── Mario Kart 64.z64
│   └── ...
└── Sony - PlayStation/
    ├── Castlevania - Symphony of the Night.chd
    ├── Crash Bandicoot.chd
    └── ...
```

Notes:

- **CHD format** — for PSX / Saturn / Dreamcast / PSP / 3DO, enable
  optional CHD compression in **Settings → Quality Profiles**. Saves
  ~40 % vs raw `.cue/.bin`. Requires `chdman` on the host —
  Settings → Maintenance shows whether it's detected.
- **Folder names** match the No-Intro / TOSEC convention. If you
  already have a Retroid SD card with different folder names
  (e.g. `gba/` instead of `Nintendo - Game Boy Advance/`), rename
  them in **Settings → Platforms → folder_name** before your first
  import.

## Mounting strategies

### NFS (recommended on home LAN)

Arcadarr's container exports `/library`. Add an `/etc/exports` line
on the host:

```
/var/lib/arcadarr/library  192.168.1.0/24(rw,sync,no_subtree_check,no_root_squash)
```

On the Retroid (Android side), use **MiXplorer Silver** or **CX File
Explorer** to mount the share. ES-DE picks it up via Settings →
External Storage.

### SMB (works on stock Android with no extra apps)

Same pattern; just use Samba on the host. Retroid's stock launcher
can browse SMB shares directly.

### Rsync (if your library is large + WiFi is slow)

Keep ROMs on the device's microSD; rsync from the Arcadarr host
on a schedule. The `retroid-pocket` template's flat layout makes
rsync diffs trivial.

```sh
# On the Retroid (Termux):
rsync -av arcadarr.local:/library/ /storage/sdcard1/Roms/
```

This only adds and updates files: it never removes anything. A file already
there with the same name, in the same folder, as one in the library is
replaced by the library's copy.

## Recommended platforms

The RP4 Pro can comfortably play through PS1 and N64. The RP5 adds
GameCube + Wii + PSP at full speed. **Pick what your device runs**
in the wizard's Platforms step:

| Device | Platforms to enable |
|---|---|
| RP4 / RP4 Pro | NES, SNES, Genesis, GBA, GB/GBC, N64 (most), PS1, DOS |
| RP5 | All of the above + GameCube, Wii, PSP, NDS, 3DS, Saturn, Dreamcast |
| RPMini | NES, SNES, Genesis, GBA, GB/GBC (low-res screen) |

You can always toggle later in Settings → Platforms.

## Companion files (saves, cheats)

The RP front-ends keep saves in their own per-emulator paths
(usually under `Saves/<emulator>/`). Arcadarr's
**Companion files** panel in the Game drawer lets you upload a
`.sav` or `.state` next to the game; you'd then sync it to the
device's emulator directory yourself. There's no automatic sync —
you bring saves over by hand or via rsync.

## Common gotchas

- **PSP `.iso` vs `.cso`** — Retroid prefers `.cso` for storage
  reasons. Arcadarr stores whatever the indexer gave you; convert
  with `cisotools` post-import if needed.
- **GameCube `.iso` is huge.** Enable RVZ compression in the
  wizard's Compression step; needs `DolphinTool` on the host.
- **No-Intro vs Redump for PSX/Saturn** — disc-based platforms use
  Redump dat files. Drop them in `$ARCADARR_DATA_DIR/dats/redump/`
  and re-run the audit.

## Cross-references

- Project root README — top-level overview
- `setup-guides/mister.md` — sister doc for FPGA users
- `auth.md` (planned) — how to lock down a NAS-hosted Arcadarr
  before a phone roams onto a non-trusted network
