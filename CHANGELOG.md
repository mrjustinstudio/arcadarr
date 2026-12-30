# Changelog

All notable changes to Arcadarr are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Before this

Arcadarr was built in a private repository from May to December 2026,
through private releases 0.0.1 to 0.10.0. That history isn't published;
0.11.0 is the first public release and starts this file. By then it had a
library browser for 50+ systems, No-Intro / Redump verification, Prowlarr
and Cardigann indexers, 11 download clients, 20 notification channels,
quality profiles, ROM patching, archive handling, encrypted backups, a
setup wizard, six themes and the RetroCouch API for the Apple TV app.

## [0.11.1] — 2026-12-30

**Who is affected:** anyone running 0.11.0. After a restart or an update,
0.11.0 could stop asking for sign-in, so anyone who could reach Arcadarr
could use it. And anyone who could reach it, even without signing in,
could send huge requests until it ran out of memory and stopped. 0.11.1
also fixes five ways files could end up outside the folders they belong
in, and blocks changes sent from other websites.

**What to do:**
1. Update to 0.11.1.
2. Open Arcadarr in a private window and check that it asks you to sign in
   (or, with no account yet, to create the admin account).

**Sign-in is turned back on once.** The first start of 0.11.1 turns sign-in
on for every install, because 0.11.0's "off" can't be told from yours. If
you had turned it off on purpose, turn it off again in Settings > Security;
it then stays off.

**Don't go back to 0.11.0:** it has the same problem again.

### Fixed
- Sign-in could turn itself off at a restart. It now stays on until an
  admin turns it off, and creating the admin account saves it as on.
- A backup from 0.11.0 put back by hand gets sign-in turned back on at the
  next start, the same way.
- A game whose title, publisher or developer was only dots could be filed
  outside the library folder. Such names are now "_", and Arcadarr refuses
  to file anything outside the library folder. A system folder that is a
  link to another drive works as before.
- A blackhole download is only looked for, and removed, inside the
  completed folder, and a removal never takes the library folder with it.
- A dat file uploaded with a path in its name could be written outside the
  dats folder. Only the name is used now.
- Links inside a download or an unpacked archive are skipped.
- An archive can't unpack into a folder next to its own.
- Changes sent from another website or another app on the same server are
  refused. Arcadarr's own pages, RetroCouch and API-key apps work as before.
- Arcadarr read a request of any size, even before sign-in, and kept it
  in memory. Now it reads at most 1 MB (413 past it). Uploads keep their
  own limits, just above each route's own check: RetroCouch saves, companion
  files and artwork (16 MB), covers (8 MB) and dat files (200 MB, newly
  checked). Routes that take a whole library's list are allowed 8 to 32 MB.

### Changed
- Releases: a tag with a hyphen (`v1.0.0-rc1`) is a pre-release. It gets
  its own image tags but not `:latest`, and its GitHub release is marked
  pre-release, and it leaves the Homebrew formula and the Helm chart index
  alone. Every other tag moves `:latest`, the formula and the index, and is
  marked Latest.

## [0.11.0] — 2026-12-27 (beta)

### Added
- **Sign-in on by default.** A fresh install shows "Create your admin
  account" and nothing else works until a password is set. Settings >
  Security has an optional "not required for local addresses" (off).
  Installs from before 0.11 keep their sign-in setting.
- **Library folder.** The Docker image sets `ARCADARR_LIBRARY_DIR=/library`,
  so imported ROMs are filed there. Without Docker, the setup wizard's
  library folder is saved and used. The wizard and `/api/system/health`
  say whether the folder exists and can be written to.
- **Runs as PUID:PGID** in Docker (default 1000:1000, `PUID=0` keeps
  root), with `UMASK`. An existing data folder is handed to that user
  once at start; the ROM library is never changed.
- `arcadarr decrypt-backup` for encrypted backups.
- `THIRD_PARTY.md`: the licenses of the bundled fonts and libraries.

### Changed
- The version shown in the app, the API and the health check comes from
  `backend/arcadarr/__init__.py` (it said "v0.0.1" before).
- The API's own pages (`/docs`, `/redoc`, `/openapi.json`) need sign-in
  when sign-in is on.
- The API key is only shown to a signed-in caller, even with sign-in off.
- No community-indexers registry by default; enter one in Settings >
  Indexers.
- The "PlayStation" and "Atari" themes are now "Gray Disc" and
  "Woodgrain". They look the same, and a saved choice keeps working.
- The RetroCouch page says it needs the RetroCouch Apple TV app (coming
  soon).
- `X-Forwarded-For` and `X-Forwarded-Proto` are only believed from an
  address in `ARCADARR_TRUSTED_PROXIES` (the request log and the rate limit
  used to read `X-Forwarded-For` from anyone). Through a proxy, "not
  required for local addresses" applies only when that proxy is trusted
  (and never with `ARCADARR_TRUSTED_PROXIES=*`), and Settings > Security
  warns about proxies next to it.
- The Python sdist and wheel include the web app, so `pipx` and Homebrew
  installs serve it. The Homebrew formula is filled in at release time.
- The Docker image builds in two stages instead of three (faster on
  Synology's classic builder).

### Fixed
- `arcadarr reset-auth` followed by a restart no longer turns sign-in off:
  the next visit shows "Create your admin account".

[0.11.0]: https://github.com/mrjustinstudio/arcadarr/releases/tag/v0.11.0
