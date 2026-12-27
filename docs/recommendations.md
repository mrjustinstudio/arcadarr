# Recommended quality profiles + indexer settings

In the spirit of [Trash Guides](https://trash-guides.info), this page
captures the operator settings that work well for ROM libraries.
**These are recommendations, not absolutes** — your goals (collecting
vs. playing, hardware target, region preference) decide.

## TL;DR — pick a preset

In **Settings → Quality Profiles**, click **Apply** on whichever
preset matches your workflow:

| Preset | What it optimizes for |
|---|---|
| **USA verified-only** | Pristine library: only No-Intro / Redump verified ROMs, USA region first |
| **Japan verified-only** | Same as above with Japan region preferred |
| **Europe PAL preference** | PAL collectors |
| **Any region, clean dump** | Quickest "fill the library" — anything that isn't a beta / proto / sample |
| **Smallest acceptable size** | Storage-constrained: rejects deluxe / DLC editions |

Each preset upserts a profile by name, so re-applying is safe — it
overwrites with current-spec values, leaves your custom edits alone if
you renamed the profile.

## Per-platform-category tuning

The default profile matches *all* platform categories. For finer
control, create per-category profiles:

### Home consoles (NES, SNES, Genesis, N64, GameCube, PSX, etc.)

```
region_order:    ["USA", "Europe", "Japan", "World"]
require_verified: true
cutoff:          50
prefer_regex:    [r"\(No-Intro\)", r"\(Redump\)", r"\(Rev [A-Z0-9]+\)"]
reject_regex:    [r"\(Beta\)", r"\(Proto\)", r"\(Demo\)", r"\(Sample\)",
                  r"\(Aftermarket\)"]
```

Notes:
- Disc-based platforms (PSX, Saturn, Dreamcast) want **Redump** dat
  files, drop them in `$ARCADARR_DATA_DIR/dats/redump/`.
- ROM-based platforms (everything else in this list) want **No-Intro**.
- Set `require_verified: true` if you have the dats loaded; that flag
  keys off "release title contains No-Intro/Redump tag" since
  pre-grab there's no hash check.

### Handhelds (GB / GBC / GBA / DS / 3DS / PSP / Vita)

```
region_order:    ["USA", "Europe", "Japan", "World"]
require_verified: false   # Many indexers don't tag handheld dumps
cutoff:          30
prefer_regex:    [r"\(No-Intro\)", r"\(Trimmed\)"]
reject_regex:    [r"\(Beta\)", r"\(Proto\)", r"\(Demo\)"]
max_size_bytes:  null
```

- DS/3DS dumps are often "trimmed" (zeroed-out unused space). Trimmed
  ROMs are smaller and play identically on Retroid / NDS emulators.
  Prefer them.

### Arcade (MAME, Neo Geo, CPS-1/2/3)

```
region_order:    ["World", "USA", "Japan"]
require_verified: false
cutoff:          0
prefer_regex:    []
reject_regex:    [r"\(Beta\)", r"\(Bootleg\)", r"\(Hack\)"]
```

- MAME romsets must match your emulator's MAME version. Add a
  `reject_regex` like `r"\(MAME 0\.7[0-9]\)"` if your emulator wants
  current-set ROMs and you want to filter out 2003-Plus / 2010
  releases.
- Romset type (Merged / Non-Merged / Split) is usually in the title.
  Prefer one and reject the others to avoid duplicate downloads.

### PC (DOS, Windows, ScummVM)

```
region_order:    ["USA", "Europe", "World"]
require_verified: false
cutoff:          0
prefer_regex:    [r"\(GOG\)", r"\(eXoDOS\)", r"\(ScummVM\)"]
reject_regex:    [r"\(KeyGen\)", r"\(Repack\)"]
max_size_bytes:  4_000_000_000   # 4 GB — installer-shaped releases
```

- `eXoDOS` is the canonical curated DOS set; prefer it over random
  ISO uploads.
- GOG releases are the most reliable "modern" Windows-era classic
  re-releases.

## Region order, in detail

The release picker scans `region_order` in order: first match wins.
Each subsequent listed region scores 20 points lower. A title with
no recognised region scores 30, so "no region tag" is worse than the
worst listed region but better than nothing.

Common configurations:

| Operator goal | region_order |
|---|---|
| North American collector | `["USA", "Europe", "World", "Japan"]` |
| European PAL collector | `["Europe", "USA", "World", "Japan"]` |
| Japan-region purist | `["Japan", "USA", "Europe", "World"]` |
| Anything in English | `["USA", "Europe", "World"]` (drop Japan entirely; it'll fall through to the default 30 score) |

## prefer_regex / reject_regex cookbook

### Always-prefer (high signal, low noise)

```
r"\(No-Intro\)"               # No-Intro verified
r"\(Redump\)"                 # Redump verified
r"\(Rev [A-Z0-9]+\)"          # Revisions; collectors want these
r"\(v\d+\.\d+\)"              # Versioned releases (e.g. (v1.1))
r"\b(Decrypted|Decompressed)\b"  # 3DS — emulators want decrypted
```

### Always-reject

```
r"\(Beta\)"                   # Pre-release
r"\(Proto\)"                  # Prototype
r"\(Demo\)"                   # Demo disc / kiosk
r"\(Sample\)"                 # Demo cartridges
r"\(Aftermarket\)"            # Modern reproduction
r"\(Bootleg\)"                # Unauthorised
r"\(Hack\)"                   # ROM hacks; use Companion files instead
r"\(KeyGen\)"                 # PC piracy
r"\(MAME 0\.[0-9]+\)"         # Wrong MAME version
r"\(NHL\d{2}\)"               # Yearly sports re-releases — pick one
```

### Conditional reject

These need judgment — what's right for one operator is wrong for
another:

```
r"\[!\]"                      # GoodTools "good dump" tag — old standard, often duplicates No-Intro
r"\(Unl\)"                    # Unlicensed — keep for quirky collectors, drop for completionists
r"\(Pirate\)"                 # Same energy as bootleg
```

## Size guards

Set `min_size_bytes` for a rough sanity floor — anything smaller is
almost certainly an empty placeholder:

| Platform category | min_size_bytes |
|---|---|
| Cartridge handhelds (GB, GBA) | `100_000` (~100 KB) |
| Cartridge consoles (NES, SNES, N64) | `100_000` |
| Disc PSX / Saturn (CHD) | `50_000_000` (50 MB) |
| Disc PS2 / GameCube | `200_000_000` (200 MB) |
| Wii (RVZ) | `400_000_000` (400 MB) |

Set `max_size_bytes` to weed out re-released bundles ("Deluxe Edition
+ DLC") that you don't want over the original retail disc:

| Platform | max_size_bytes |
|---|---|
| PSP UMD | `1_900_000_000` (1.8 GB — single UMD) |
| GameCube | `1_500_000_000` (1.4 GB single-layer disc) |
| Wii | `4_700_000_000` (4.7 GB single-layer DVD) |
| Wii U | `8_000_000_000` (most retail Wii U discs) |

## Indexer recommendations

Arcadarr never bundles indexers. Two ways to add them:

### Prowlarr (recommended)

The same Prowlarr instance you use for Sonarr / Radarr / Lidarr also
serves Arcadarr — just configure your ROM-shaped indexers there and
point Arcadarr at it (`Settings → Indexers → Prowlarr URL + API key`).

Prowlarr's category mapping handles platform routing for you. Most
ROM-tracker indexers tag releases under categories `4320` (Games/Other),
`4340` (Games/Handheld), or `4380` (Games/ROM); some go further and
add platform-specific categories like `4450` (PSX).

### Cardigann YAML

For sites Prowlarr doesn't have, write or import a Cardigann YAML
definition. Drop it in `$ARCADARR_DATA_DIR/indexers/<name>.yml` and
Arcadarr picks it up at the next scan.

The Settings → Indexers → **Federated registry** browser provides
one-click installs from the community registry at
[mrjustinstudio/community-indexers](https://github.com/mrjustinstudio/community-indexers).

## Auto-grab cap + pacing

In `services/grab_sweep.py`:

- `cap=5` — at most 5 games dispatched per sweep tick.
- `pacing_seconds=1.0` — 1 s between Prowlarr calls.

These exist to keep operators good citizens of their indexer's rate
limits. Prowlarr itself rate-limits *its* upstream indexers, so going
faster doesn't help; it just queues up at the Prowlarr layer.

If you have a big "wanted" list to fill, increase `cap` to 20–50 and
let it run overnight rather than tightening the loop interval.

## Cross-references

- [`architecture.md`](architecture.md) — how `pick_release()` scoring
  fits into the auto-grab loop.
- `setup-guides/` — device-specific bits.
