# Platform plan

The goal is for Arcadarr to run everywhere Radarr runs: Windows, macOS,
Linux, Docker, the common NAS systems and FreeBSD. This is a plan only;
nothing here is built yet.

## Where things stand

Already shipped from `release.yml` on a tag:

| Target | How | State |
|---|---|---|
| Docker | `ghcr.io/…/arcadarr`, linux/amd64 + linux/arm64 | Main install path |
| Python | sdist (+ optional PyPI) → `pipx install arcadarr` | Works anywhere with Python 3.11+ |
| macOS / Linux | Homebrew tap formula (experimental) | Installs from the sdist; needs the tap repo |
| Kubernetes | Helm chart (GitHub Pages) | Templated in CI |
| Unraid | Community Applications XML (`dist/unraid`) | Docker-based |
| Umbrel, CasaOS | App manifests (`dist/umbrel`, `dist/casaos`) | Docker-based |
| Synology | Container Manager with the Docker image | Wiki guide only |

What makes porting easy or hard:

- **Pure Python plus wheels.** Everything is Python 3.11+, but some wheels
  are compiled (native) code:
  - `pydantic-core` (Rust)
  - `cryptography` (Rust)
  - `uvicorn[standard]` extras (`uvloop`, `httptools`, `watchfiles`).
    Uvicorn falls back to pure-Python versions when these aren't there;
    `uvloop` doesn't exist on Windows at all.

  Wheels exist for Windows, macOS and Linux (glibc and musl, x86-64 and
  arm64). **FreeBSD and 32-bit ARM have no wheels.** There, the Rust crates
  have to be built from source or taken from the OS's own packages.
- **One data folder.** `ARCADARR_DATA_DIR` holds the database, covers,
  dats and backups, so each platform only needs a sensible default folder
  and a service wrapper.
- **The frontend is static.** It's built once in CI and shipped inside the
  Python package (`arcadarr/static`), so no platform needs Node.
- **Optional outside tools.** These are used when found and skipped when
  not:
  - `chdman` (CHD) and `DolphinTool` (RVZ)
  - `unrar`, plus the optional Python packages `py7zr` and `zstandard`

  Packages should bundle the Python ones and document the programs.
- **Hardlinks.** Imports hardlink and fall back to a copy. Hardlinks work on
  NTFS, APFS, ext4, ZFS and Btrfs within one volume. They don't work on
  FAT/exFAT or across SMB shares, so the copy fallback matters on Windows
  and on NAS mounts.
- **Windows paths.** One test (`test_launch`) already fails on Windows
  because of path separators. The test suite has never run on Windows or
  macOS in CI.

## Per platform

### Windows

**What's needed**
- A portable zip with its own Python, so nothing needs installing:
  - python-build-standalone or the "embeddable" CPython;
  - the wheels unpacked into `Lib/site-packages`;
  - an `Arcadarr.exe` launcher.
- An installer, built with Inno Setup or WiX. It should:
  - offer "run as a Windows service" (WinSW or NSSM wraps `arcadarr`);
  - add a Start-menu shortcut that opens `http://localhost:6502`;
  - add an optional firewall rule.
- Default data folder `%ProgramData%\Arcadarr`. A portable install keeps
  data next to the exe.
- An optional tray icon (start/stop, open UI), as Radarr has. This is nice
  to have, not needed for v1.

**What's hard**
- **Code signing: decided, unsigned.** The maintainer chose not to pay for an
  Authenticode certificate. Windows builds ship unsigned, as a zip and a
  free Inno Setup installer. SmartScreen warns on first run, so the install
  guide gives numbered steps: click **More info**, then **Run anyway**.
  PyInstaller-style frozen exes also trip antivirus false positives; an
  embedded interpreter plus plain `.py` files avoids most of that, which
  matters more without a signature.
- **Path bugs.** Test separators, `os.link` on network drives, long paths,
  and drive letters in remote path mappings.
- **Services.** They run as LocalSystem by default, which can't see the
  user's mapped drives. The guide must say to use UNC paths or a service
  account.

### macOS

**What's needed**
- Homebrew already works: `brew services start arcadarr` gives a launchd
  service. This covers most macOS users.
- Later, an `Arcadarr.app` (universal2: Intel + Apple silicon) with an
  embedded Python, a menu-bar icon, and a LaunchAgent for start at login.
- Default data folder `~/Library/Application Support/Arcadarr`.

**What's hard**
- Gatekeeper. An app outside Homebrew needs an Apple Developer ID ($99 a
  year) plus notarization in CI, otherwise users have to right-click >
  Open.
- Universal2 builds need universal2 or per-arch wheels for every
  dependency that has native code.
- Arcadarr needs Full Disk Access prompts for library folders on external
  drives.

### Linux (bare metal)

**What's needed**
- Document `pipx install arcadarr` plus a shipped systemd unit
  (`arcadarr.service`, user `arcadarr`, `ARCADARR_DATA_DIR=/var/lib/arcadarr`).
- A self-contained tarball per arch (x86-64, arm64; armv7 for older Pis),
  with embedded Python like the Windows zip. This matches Radarr's
  `.tar.gz`.
- Later:
  - `.deb` and `.rpm` packages, via nfpm from the same tarball;
  - an AUR package, which the community usually makes once the tarball
    exists.

**What's hard**
- armv7 has no prebuilt `pydantic-core` or `cryptography` wheels, so CI has
  to build them under QEMU, which is slow.
- glibc and musl need separate tarballs.
- Distro Python versions vary. The embedded Python avoids that.

### Docker

**What's needed** (it's already the main path; these are refinements)
- `PUID`/`PGID`/`UMASK` support, as LinuxServer images have. NAS users
  expect it, and files on shares need the right owner. This is currently
  missing.
- A `HEALTHCHECK` that calls `/api/system/health`.
- Optionally a linux/arm/v7 image, for older Pis and Synology ARM boxes.
- The optional tools in the image: `py7zr`, `zstandard`, `unrar-free` or
  `unar`. `chdman` from `mame-tools` could go in a `-full` tag to keep the
  main image small.

**What's hard**
- armv7 builds share the wheel problem described under Linux.
- `mame-tools` adds a lot of size.

### NAS

- **Synology.**
  - **Now:** Container Manager (DSM 7.2+) with the Docker image. The guide
    exists (wiki 02-install).
  - **Native:** a SynoCommunity SPK built on their `python311`+ package.
    This needs cross-compiled wheels for each Synology arch and their
    review process.
  - **Hard part:** DSM's permission model. The package user needs access
    to shared folders.
  - **Verdict:** worth doing only if users ask; Container Manager covers
    most models from the last five years.
- **Unraid.**
  - **Now:** the CA template is shipped.
  - **Still to do:** submit the template to the Community Applications feed
    (a PR to a template repo) and keep `PUID`/`PGID` in it once Docker
    supports them.
- **TrueNAS SCALE.**
  - Since 24.10 its apps are plain Docker Compose. A "Custom App" with the
    image works today, and the wiki should get a short guide.
  - Next is a PR to the TrueNAS apps catalog (`truenas/apps`). It needs an
    `app.yaml`, a questions schema and test values. The ix-apps review is
    slow but routine.
- **TrueNAS CORE** (FreeBSD jails): legacy and in maintenance only. It's
  covered by the FreeBSD package below, if that ever exists.
- **QNAP.** Container Station runs the Docker image. A short guide is
  enough.

### FreeBSD

**What's needed**
- An rc.d script.
- A FreeBSD port (`www/arcadarr` or `games/arcadarr`) depending on the
  ports' `py-pydantic-core`, `py-cryptography`, `py-uvicorn`,
  `py-sqlalchemy20` and so on.
- Alternatively, a tarball for `pip install` into a venv, with those
  packages taken from `pkg`.

**What's hard**
- No PyPI wheels for FreeBSD, so building from source needs a Rust
  toolchain.
- Port versions trail PyPI. Arcadarr's minimums (FastAPI ≥0.168, Pydantic
  ≥2.14 …) may be newer than the ports tree, so the version floors may
  need loosening.
- No GitHub-hosted FreeBSD runners. Testing needs a VM action
  (vmactions/freebsd-vm) or a cross-built check.
- Small audience.

## Suggested order

1. **CI on Windows and macOS.** Add `windows-latest` and `macos-latest` to
   the backend test job and fix the path bugs it finds (`test_launch` first,
   then the bash-only tests, which should skip off Linux). This is cheap,
   and every later step depends on it.
2. **Docker polish.** A `HEALTHCHECK` and the optional archive tools in the
   image (`PUID`/`PGID`/`UMASK` are done). This helps every NAS user at
   once.
3. **NAS guides and catalogs.** Write guides for TrueNAS SCALE custom app
   and QNAP. Submit the Unraid CA feed PR, then the TrueNAS apps catalog
   PR.
4. **Linux bare metal.** Ship the systemd unit with pipx docs, then the
   self-contained tarballs (x86-64, arm64).
5. **Windows.** Build the portable zip from the same embedded-Python
   pipeline, then the Inno Setup installer with a service option. Both
   ship unsigned (decided), with the SmartScreen steps in the guide.
6. **macOS app.** Homebrew covers it until then. Build `Arcadarr.app`
   signed and notarized, which depends on an Apple Developer account.
7. **Extra arches and packages.** armv7 image and tarball, `.deb`/`.rpm`.
8. **FreeBSD and Synology SPK.** Only on user demand. Each needs a port or
   community-package review and ongoing upkeep.

Steps 4–6 share one build: "embedded Python + wheels + launcher" per
OS/arch. Build that tooling once (`scripts/build-bundle.py` or similar) and
each platform becomes mostly packaging.

## Open decisions

Decided: Windows builds ship unsigned, with no code-signing certificate.

1. Pay for an Apple Developer account for a notarized `.app`, or stay
   Homebrew-only on macOS?
2. Support 32-bit ARM (armv7)? Slow CI, and only older Pis and NAS boxes
   need it.
3. Is it OK to submit to outside catalogs (Unraid CA, TrueNAS apps,
   SynoCommunity, FreeBSD ports) under the project's name?
