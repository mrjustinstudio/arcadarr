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

## [0.12.0-beta.3] — 2026-12-31 (beta)

**Image tags:** `:0.12.0-beta.3` and `:beta`. `:latest` stays on 0.11.1.

### Added
- **PostgreSQL, as an option:** set `ARCADARR_DATABASE_URL` to a PostgreSQL
  database instead of the built-in SQLite file. The image includes its
  driver (`pip install 'arcadarr[postgres]'` otherwise). Every test runs
  against a real PostgreSQL 19 on each change; nobody has run a real install
  on it by hand yet. Arcadarr doesn't back up PostgreSQL: Backups, Status,
  Updates, the scheduled job and the log before an upgrade all say so, and
  never show a backup that wasn't made. See docs/migrating-to-postgres.md.
  SQLite installs notice nothing, except the next lines.
- **`arcadarr migrate-db` is safer:** it looks at the target first and
  changes nothing when it already holds an Arcadarr database with rows
  (it says how many games) or tables of another app with the same names,
  told apart by their columns, not only their names.
  The new `--replace` empties an Arcadarr target first; `--yes` never
  does. It checks every value fits before copying anything, copies in one
  transaction (a run that stops part way leaves the target as it was),
  copies the record of which migrations ran, compares every table's row
  count after, and never prints the target's password.
- **The health check says which running server answered:**
  `GET /api/system/health` has `instance`, a random value made each time
  the server starts, signed in or not. RetroCouch lists a server that
  answers on two addresses (a NAS on two networks) once instead of twice.
  It's kept in memory only, comes from nothing on the machine, and changes
  on a restart.

### Changed
- **A game's title is at most 255 characters**, checked where it comes in:
  adding a game or a discovery answers that it's too long, and a list
  import, a move from ES-DE/LaunchBox/RomM or a dat title wanted from the
  completeness page skips the row and says why. Before, a longer one was
  saved on SQLite.
- **Database errors are answered in words:** a number too big, text too
  long for its column or a NUL character is a 422 or 400 with a reason
  instead of a 500, and a busy database is a 503.

## [0.12.0-beta.2] — 2026-12-31 (beta)

**Image tags:** `:0.12.0-beta.2` and `:beta`. `:latest` stays on 0.11.1.

### Fixed
- **The Python package is on the release again:** 0.12.0-beta.1's release
  stopped before its sdist and wheel were uploaded. Its check that both carry
  the web app piped a file list into `grep -q`, and the broken pipe that gives
  counted as a failure. Each list now goes to a file first, here and in the
  release's other checks, CI's image check and the API fuzzer's sign-in
  check, which could miss a failed sign-in the same way. Nothing in the app
  changed.

## [0.12.0-beta.1] — 2026-12-30 (beta)

**Image tags:** `:0.12.0-beta.1` and `:beta`. `:latest` stays on 0.11.1, the
newest full release, until 0.12.0 itself.

### Added
- **Quality checks** (`.github/workflows/quality.yml`, in the public repo or
  started by hand): secret scan, Semgrep, an image scan, every route signed
  out and as a User, an API fuzzer, ZAP, browser journeys with axe, and
  Lighthouse. Each runs against a throwaway copy with made-up games that
  can't reach the internet. Every tool is pinned, and the workflow can only
  read. `.github/workflows/security.yml` adds CodeQL (Python and JavaScript,
  weekly and by hand) and npm audit plus pip-audit. After the fuzzer and ZAP,
  a check fails the run if the copy went down, or if the admin was signed
  out partway (only a warning after ZAP, whose crawler clicks Sign out), and
  CodeQL fails when it writes no results at all. The fuzzer covers every
  route, admin ones included, apart from those that would end or weaken its
  own admin, and fails if its sign-in stopped working;
  `backend/tests/test_odd_input.py` gives every route, those included, odd
  values for each field and odd bodies, and fails on any 500.
- **Five languages**: English, Español, Français, Deutsch and Português
  (Brasil). Pick one in the account menu (top right) or on My account; it
  changes the pages at once. Each person's choice is kept on their account,
  and without an account (sign-in off) this device keeps it; nothing picked
  follows the browser. The server's messages come in the same language.
  The four translations were made by machine: TRANSLATING.md says how to
  help fix them. Names of games, systems and apps stay as they are.
- The Docker image has a HEALTHCHECK, so Docker, Synology and Unraid show
  when Arcadarr stops answering. It fails only when Arcadarr or its own
  database doesn't work, never for an offline library folder or another app
  (the health answer's new "database" field).
- **Move from another app** (Games > Import, admins only): bring your games,
  files, favourites, collections and play counts from **ES-DE** (a zip of
  its folder, or the folder), **LaunchBox** (a zip of its Data folder, or the
  folder) or **RomM** (its address and a read-only client token, used once
  and never saved). A preview shows what's already there, matched (by
  checksum first), to choose, new, or on a system Arcadarr doesn't know;
  nothing is saved until Confirm, which backs up first. Running it again
  changes nothing. Ratings and other things Arcadarr has nowhere for are
  listed with their values, and the list can be saved as CSV. Added games
  aren't monitored unless you tick it. Uploads are size-checked, only the
  files needed are unpacked, unsafe paths are refused, and the uploaded copy
  is deleted after the read, on Cancel and at the next start. The panel also
  saves your own things as JSON or CSV for leaving. See
  [docs/moving-over.md](docs/moving-over.md).
- **People and roles** (Settings > Users): more than one person can sign in,
  each with their own name and password, as an **Admin** (everything) or a
  **User**. A User browses the library, Wanted, History, the calendar and
  the Dashboard counts, and changes nothing: no settings, no downloads, no
  deleting, no live events. They see no file paths, folder paths, indexer
  addresses or download links (a game's file shows by its name only).
  Admin pages say "Only admins can open this page" instead of failing.
  - Today's account becomes the first admin, named **admin**; its password
    is unchanged. While it's the only account the sign-in page still asks
    for the password only. Once a second person is added it asks for a name
    too, and Settings > Users says which name is yours before you add them.
  - The last admin can't be removed or made a User. Changing someone's role
    or password signs them out everywhere. **My account** (the person icon)
    changes your own password. Every change is recorded with who made it.
  - "No sign-in on this network" still works, but a person who is signed in
    keeps their own role at home. With two or more people it gives a
    warning on System > Status and Settings > Users, with a button to turn
    it off.
  - Wrong passwords for one name slow that name's next tries down (a few
    seconds at most); they never lock the name, so a stranger can't keep
    its owner out. A name that doesn't exist takes the same time as a wrong
    password.
  - `arcadarr reset-auth` resets one admin's sign-in (the first admin, or
    `--name NAME`); everyone else keeps theirs. That admin sets a new
    password on the sign-in page.
  - Database: migration 4 adds the `users` and `audit_events` tables (the
    usual backup is taken first).
- **Several library folders**, like Radarr's root folders (Settings > Library
  Folders): a second drive or another NAS next to today's library. Each shows
  free space and whether it can be reached. Today's folder becomes folder 1
  and keeps following `ARCADARR_LIBRARY_DIR`; nothing moves.
  - Where new games go: the game's own choice (in its details), then its
    system's, then the default folder. One system can be spread over several
    folders. Changing a choice moves nothing.
  - Read-only folders: Arcadarr reads and plays what's there but never writes,
    renames, recycles or deletes anything in them, gamelist.xml included.
  - A folder that can't be reached for 30 seconds (a sleeping NAS drive can
    take 10 seconds or more to wake, so a slow answer shows "Checking…"
    first, with no warning), or shows empty when it had games, gives a
    warning on System > Status. Its games
    are never counted as missing, the audit's clean-up leaves them alone,
    nothing downloads for them, imports aimed there wait, and RetroCouch says
    the folder is offline instead of "missing". The row says why ("This
    folder is empty, but had 1,200 games"), and **It really is empty** is
    there for a folder someone cleared on purpose. A folder Arcadarr can't
    write to (a read-only Docker mount) says "Arcadarr can't write here", gets
    a warning on Status, and isn't used for new games. When Arcadarr only
    reads the library in place (File imports off, or
    ARCADARR_LIBRARY_ORGANIZE=false) such a folder just says "Read in
    place", with no warning. An import whose only folder is a main folder
    Arcadarr can't write to waits with that reason instead of failing. RetroCouch opens a
    game's file directly first, so a slow folder doesn't stop it, and plays
    games recorded through a link.
  - Scan a folder in place from its row. Nothing is moved. A system folder
    that is a link still works (people link ROM folders in), but links inside
    it aren't followed for new games; games already recorded through a link
    keep their files. Files changed in the last 5 minutes, or still growing,
    wait for the next scan. Each folder listing has 30 seconds, so a share
    that hangs halfway ends only its own scan.
  - gamelist.xml is written in each writable folder that holds a system,
    listing the ROMs in that folder.
  - API: `GET /api/library-folders` (with where new games go), add, change,
    remove and `PUT /api/library-folders/defaults`; `POST /api/games` and
    `PATCH /api/games/{id}` take an optional `library_folder_id`, and a
    game's details say which folder its new files go to. Same shape as
    Bindarr's.
- **Restart and Shut down** in the new account menu (the round person
  icon at top right). Arcadarr finishes running file moves and database
  writes first (up to 2 minutes), the page shows "Restarting…" and reloads
  by itself when Arcadarr is back. In Docker there's only Restart, because
  the container would start it again after a shut-down. Both are in the
  log, and on the live events feed.
- **System > Updates**: every recent version with its notes from the
  GitHub release, "You're on this one" on the installed version, and how to
  update (Docker Compose commands, or update the container in Unraid,
  Synology, TrueNAS or CasaOS). The notes are fetched only when the page is
  opened, at most every 6 hours, and never with the update check off.
- A count on **System** in the sidebar for failing health checks and a new
  version.
- **A backup before every upgrade.** When a new version opens the
  database, it backs it up first, named for both versions
  (`arcadarr-<when>-v0.11.0-before-0.12.0.db.gz`), and System > Backups
  marks it "Before the upgrade to 0.12.0". If the backup fails, nothing
  is changed. The newest 3 of these are kept apart from the regular 7.
- **A page instead of a crash** when the database can't be opened: one
  from a newer Arcadarr (left untouched), a backup before an upgrade that
  failed, or an upgrade that stopped (naming the backup to go back to).
  Every page shows what happened and the steps to fix it; the health
  endpoint answers 503. `arcadarr restore` now works in that state.
- **Links to a game.** `/games?platform=<slug>&q=<title>` (how Requestarr
  links games) opens that game when exactly one title on the system
  matches, ignoring case, punctuation and a leading "The"; otherwise it
  shows the filtered list. The Games search box and the open game now
  live in the address (`?q=`, `?game=<id>`), so they survive a reload and
  can be shared.
- **`ARCADARR_LIBRARY_ORGANIZE`** (`true`/`false`) sets "File imports into
  the library" from the environment, so a read-only, in-place library
  can be declared in compose. It wins over Settings > Maintenance, where
  the checkbox then shows it's set by the environment and can't be
  changed; `GET /api/settings` lists such keys in `env_controlled`.
- **URL base.** Serve Arcadarr under a sub-path such as `/arcadarr`
  behind a reverse proxy: Settings > General (new) or
  `ARCADARR_URL_BASE`, applied at the next start. The web app, API,
  /docs, /metrics, the live-updates socket, the calendar feed and
  RetroCouch's `/api/couch` (including its cover and screenshot links)
  all move with it; `/` redirects to the base. The default stays the
  root. The web app is now built with relative asset paths and the
  server fills in the base, so nothing changes for root installs.
- **Wanted > Cutoff Unmet.** Monitored games whose best copy scores below
  their quality profile's cutoff, with the score and the cutoff. **Search
  all** (and Search for the selected games) on both Missing and Cutoff
  Unmet searches every game now, one a second, in the background.
- **New notification events:** grabbed, upgraded (an import that replaced
  a lower-scoring copy; it used to send "imported"), health issue and
  update available. Each channel in Settings > Notifications now has
  "Send on" switches for every event.
- **Per-user data folder for pip/pipx installs.** Without
  `ARCADARR_DATA_DIR`, data goes to `~/.local/share/arcadarr`,
  `~/Library/Application Support/Arcadarr` or `%LOCALAPPDATA%\Arcadarr`
  instead of `./data`. An existing `./data` keeps working, with a notice
  at start-up and on System > Status. Docker and the packages are
  unchanged.
- **System > Status.** Version (and whether a newer one is out), database
  type and size with its schema version, the last backup, every scheduled
  job's next and last run, and health checks: database, disk space,
  library and data folders, recycle bin, indexers (set up, definitions
  that didn't load, recent search failures, Prowlarr reachable), download
  clients (set up, each one reachable) and the last import-list run.
  Network checks are cached for 15 minutes; Check again redoes them. The
  checks run every 30 minutes and send the new `health_issue`
  notification when one starts failing.
- **Safe upgrades.** The database now has a schema version and numbered
  migrations (recorded in `schema_migrations`), run once and in order at
  start. A database or backup made by a newer Arcadarr is refused instead
  of being run against. A test upgrades a database made by v0.11.0.
- **New version notice.** Once a day Arcadarr asks GitHub for its latest
  release (one anonymous request, nothing about the install sent) and
  shows a small banner with a link to the release notes when there's a
  newer one. Pre-releases are never offered. Settings > About > Updates
  shows the result, with Check now and a switch to turn the check off.
- **Backups and restore in the web app.** System > Backups lists each
  backup (date, size, version, encrypted or not) with Back up now,
  Download, Delete and Restore, plus Restore from file for an uploaded
  backup. Restore asks first and always takes a fresh backup. New
  `arcadarr restore` command. Backup names now carry the version that made
  them; a backup contains your keys and passwords, so keep it private.
- **Light mode.** Every theme now comes in light and dark. Settings >
  Appearance > Light or dark: System (the default, follows the device and
  changes with it), Light or Dark. Gray Disc, light before, gains a dark
  palette. Text, accents and status colours reach WCAG AA (4.5:1) in all
  twelve combinations.
- **Light and dark icons.** The favicon follows the browser's light or dark
  setting (a dark tile with the letter lit on dark browsers), with PNG and
  maskable home-screen icons and an Apple touch icon.

- **In-place library switch.** Settings > Maintenance > Library > File
  imports into the library. Off leaves imports where they land and only
  reads the library folder, so it can be mounted read-only.

### Changed
- Pages load faster: the web pages, scripts and styles go out compressed
  (gzip) to a browser that asks, and the fingerprinted scripts and styles are
  kept for a year. API answers are never compressed.
- The Docker image no longer carries pip (or the copy Python keeps for
  ensurepip): it was only needed to install Arcadarr, and it brought an old
  copy of part of setuptools (CVE-2025-47273).
- The API description (`/openapi.json`, and `docs/openapi.json` for the
  public routes) says who may call each route: `security` on every route
  that needs sign-in, and `x-admin-only` on every route a User can't call.
- **Releases are signed and carry a parts list.** Each image has a build
  record (SLSA provenance) and a parts list (SBOM, SPDX) of every package
  inside it, and is signed through Sigstore by GitHub. Check a download with
  `gh attestation verify oci://ghcr.io/mrjustinstudio/arcadarr:<version>
  --owner mrjustinstudio`. The release page has the build record and both
  parts lists as files.
- **Image tags:** a version (`0.12.0`, no "v"), `:0.12` and `:0` for its
  latest fix, `:latest` for the newest full release and `:beta` for the
  newest of all, betas included. A tag only moves forward: an older fix
  never takes `:latest`, or the Homebrew formula, from a newer release. A
  release must be a commit on main whose version has no image yet. A full
  release that can't be signed stops: its version tag is pushed, unsigned,
  and nothing else moves. A beta that can't be signed goes on, and its notes
  say so. The release notes are the version's CHANGELOG section. The Umbrel
  file is pinned to the signed image's digest.
- **A beta's Python package is found:** Python names 0.12.0-beta.1
  `arcadarr-0.12.0b1.tar.gz`, and the release checks now look for that name.
- **The tests and releases run on one pinned machine** (ubuntu-24.04 and
  Node 26.13.1), and every outside action and the images the builders run
  are pinned too. One extra test job runs the website on the newest runner
  and Node 26, so a newer machine fails there first; it never holds up a
  release.
- The menu, close and fold icons of the sidebar and phone menu are Lucide's,
  like every other icon.
- Counts read right with one ("1 game", "1 event") and big numbers get a
  separator ("1,234 games").
- The log now says which database migrations ran ("Database migration 4 done: …"), or that the database was already up to date, next to the line about the backup taken before an upgrade.
- **The sidebar is grouped the Radarr way**, with System last: Games
  (Library, Discover, Import, Collections, Franchises, Platforms),
  Calendar, Activity (Queue, History), Wanted, RetroCouch, Settings and
  System (Status, Backups, Updates, Audit, Logs). A group's pages open
  under it while you're on one of them; the phone menu lists them all.
- **One account menu instead of loose buttons**: the theme picker and
  Sign out moved behind the round person icon at top right, which is now
  on phones too.
- **A toolbar row on every list page**, the way Radarr and Sonarr do it:
  actions on the left as an icon over a short name (Refresh, Add game,
  Select, Search all…), and on the right Options, View, Sort and Filter.
  On Games, Wanted, Activity, History, Calendar, Platforms, Discover, Audit
  and Logs.
- **Games has three views: Posters, Overview and Table.** Overview shows
  each game's cover, system, year, status and the start of its description.
  Table has columns you pick under Options (System, Year, Status,
  Monitored, Rating, Added); Posters has Small, Medium and Large. The view,
  sort, poster size and columns are remembered in this browser.
- **Sorting Games now sorts the whole library**, not just the page you're
  on: by title, date added, release date, rating or system. The API takes
  the same choice: `GET /api/games?sort=added` (title, added, released,
  rating, system).

- **Icons** are now one set (Lucide) everywhere instead of symbols and
  emoji: the sidebar, empty pages, close and remove buttons, the monitor
  bookmark on each game, test results and the verified badge. Buttons that
  showed only a symbol now have a name for screen readers.
- The new-version banner reads "Arcadarr 0.12.0 is out. You have 0.11.0."
  with **What's new** (opens System > Updates) and Hide, and is readable
  in light mode.
- **Every page shows its states the same way.** While a page loads it
  shows grey shapes in its own layout (adding "Still working…" after 5
  seconds) instead of the word "Loading…". When something fails, a card
  says what happened in a plain sentence, with Try again and the
  technical text under "Show details".
- **"Can't reach Arcadarr. Retrying…"** across the top when the server
  stops answering. Pages keep what they showed and refresh by themselves
  when it's back. A download client that's down doesn't set it off.
- **The app's own dialog instead of the browser's pop-ups**: each one is
  titled with what it does, starts on Cancel, has a red button named for
  the action, and Esc closes it. Adding games to a collection is now a
  list to pick from instead of typing a number. A patch that's applied
  (or fails) shows a note at the bottom right.
- **Test checks what's typed.** Every Test button (metadata, Prowlarr,
  download clients, notifications, import lists, RetroAchievements, and
  the setup wizard) now checks the values in the form before they're
  saved, as in Radarr; it used to test the saved values. A secret left
  as "***" uses the saved one. Nothing is saved by a Test. The Test
  endpoints take an optional `{"values": {...}}` body for this; without
  one they test the saved values as before.
- **Health counts the library.** The overall status is "degraded" when
  Arcadarr needs to write to the library folder and can't, or the folder is
  missing. A read-only in-place library is ok ("Read-only (in-place
  library)"), and so is no library folder at all.
- **The open health endpoint shows less.** Without sign-in or the API key,
  `/api/system/health` returns only the overall status and version (plus
  what a RetroCouch TV needs to find the server). Paths, free space and the
  per-check detail need sign-in or the key.
- Status colours (done, failed, needs a look) come from the theme instead
  of fixed values, so they stay readable on light pages.
### Fixed
- **"Database is locked" errors on a busy server.** An automatic search
  kept its first save open while it waited on Prowlarr and the download
  client, sometimes for half a minute, and every other save waited behind it
  and then failed (saving a setting, deleting an API key, linking a TV,
  adding a save file). It now saves before each wait. A library scan saves
  at least once a second and before hashing a big file. A save waits up to
  10 seconds for another one, not 5, and if it still can't, the answer is
  "Arcadarr is busy saving something else" (503, try again), not a 500.
  Found by the API fuzzer.
- An address or header that can't be sent (`http://[::1`, a header with
  accents) no longer gives a 500 when a dat source is fetched or the indexer
  registry is read: it counts as a failed fetch and says why. A save file
  added for a copy that isn't the game's gets "This game has no such copy."
- A folder or file path with a NUL character in it (Import, the setup
  wizard, library folders, Move from another app) is refused with a 400 in
  words. On Linux it was a 500.
- The Import page fits a 360 px phone again: the "Move from another app"
  file picker was as wide as its text in the system's font and pushed the
  page sideways. The game drawer's file pickers can shrink too.
- A failed quality check prints every error, warning and traceback from the
  throwaway copy's log, not only its last lines.
- Dat sources: a name longer than a file name can be (64 characters) is
  refused when saved, and so are an address that isn't a web address and a
  header with accents or line breaks. A source saved before this can't stop
  a fetch: it fails alone, with a short reason, and the rest still run. An
  uploaded dat file's name too long to save is refused in words. Each was a
  500. A save file's name is cut to the 255 characters its column holds.
- The indexer registry address is checked when saved. One saved before that
  can't be used is a setting to fix in Settings > Indexers (409), not
  "couldn't reach".
- **Saving the same setting twice at once** (a double click, or two tabs) no
  longer gives a 500. A setting is saved in one statement, a settings form is
  saved whole or not at all, and clearing one can't clash either. The same
  goes for indexer health (two searches at once no longer lose a count),
  discovered games (the loop and Run now at once), and the main library
  folder, which is now made at start-up instead of by the first page that
  reads the folder list. Any clash left answers 409, "This was changed at the
  same moment. Try again.", and is logged as an error. Found by ZAP.
- **Settings > Schedules**: a tick made right after typing an interval is no
  longer lost (it's sent when the interval's save ends), and a save the
  server refuses now says why.
- **Database errors in the log no longer show the values being saved**, which
  could be a password or API key being saved when the error happened (the
  log file and the Logs page).
- Phones and touch screens: every button, the sidebar group's links in the
  menu, the Library filter, the log search and the choice box in a
  confirmation are at least 44 px tall.
- Screen readers: the game drawer is a dialog named after the game (focus
  goes in, Escape closes it, focus comes back); the sign-in page has a main
  landmark and a heading; the "Setup not complete" banner is a named region.
  Found by axe in the new browser journeys. The drawer keeps Ghost's frosted
  background in light and dark, which the change had dropped.
- Ghost: the frosted glass (sidebar, cards, the game drawer) blurs in Chrome
  and Edge again. The build kept only the Safari spelling of the blur.
- Scan my library recognises Arcadarr's own system folder names ("Nintendo -
  Game Boy"), so a library Arcadarr filed scans back in, after a move to a
  new server for example. They were listed as "Not scanned".
- The MiSTer, Retroid Pocket and Steam Deck guides copied the library with
  `rsync --delete`, which erases everything on the device that isn't in the
  library (BIOS files, saves, other ROMs). The commands no longer delete
  anything, and each says that a file with the same name is replaced.
- The README and the example compose file no longer offer PostgreSQL: no
  release includes its driver, so it can't work. The Postgres guide says so.
- A User's pages no longer ask for the update notice or the setup banner
  (both are an admin's; the update check answered 403 on every page), and
  the Wanted page no longer jumps while it loads (on a phone the list moved
  down when the banner and the system names arrived). Found by Lighthouse.
- Settings > Security has a Backups box for the backup passphrase, the
  webhook address and its header. System > Backups already sent people
  there to set the passphrase, but there was no box for it.
- **Security**: the pages allow no inline styles (the start-problem page
  allows only its own style block, by its hash), no plugins and no forms sent
  elsewhere. Pages are kept apart from other sites' windows (COOP, COEP,
  CORP), and browser features no page uses (camera, microphone, location,
  USB and more) are off.
- **Security**: covers from the metadata sites (search results, Discover, a
  game whose cover isn't saved yet) come through Arcadarr
  (`GET /api/covers?url=`), so pages load pictures only from Arcadarr and the
  sites never see who looks at what. Only public web addresses (every
  redirect checked, NAT64 included), only real pictures (never SVG), at most
  10 MB; a cover that can't come shows a plain placeholder. From Bindarr.
- A whole number too big for the database (past 9223372036854775807) in an
  id, a page offset or a field is a 422 that says so, never a 500. It was a
  500 on 67 routes.
- **Security:** changing only the address of a saved connection (Prowlarr,
  a download client, an import list, an alert service, the backup webhook)
  kept its saved key, token or password, so Save and Test sent it to the
  new address. Both now ask for it again when the scheme, host, port, path
  or login name changes, and the new address is never called with the old
  one. Admins only; affects 0.11.1 and earlier.
- Screen readers name every drop-down (the edition and patch pickers and the
  file kind in a game's drawer, the active download client, the webhook's
  action and name), and links inside sentences are underlined, not told
  apart by colour alone.
- A big library (over about 32,000 games) works at once: selecting all and
  monitoring, unmonitoring or deleting, a collection holding that many
  games, Wanted > Cutoff Unmet, and searching every wanted game used to
  fail with "too many SQL variables".
- Changing a game, quality profile, collection or auto-monitor rule with an
  empty value (null) where one is needed, or with text longer than the
  database keeps, is refused with a clear 422 instead of failing with a
  server error. A null in a quality profile's lists no longer breaks the
  Quality page afterwards.
- Counts in the server's messages are written as the website writes them:
  1 234 in French (a narrow space), 1234 but 12.345 in Spanish, 1.234 in
  German and Portuguese. They used a full stop in every language but English.
- System > Status's Prowlarr and download-client checks, kept for 15
  minutes, came in the language of whoever looked first. They're kept in
  English now and shown in each person's language.
- Backups put back from a file, and move-over zips, may be up to 2 GB;
  everything else keeps the 1 MB request limit of 0.11.1.
- Moving over refuses a game list with a DOCTYPE in any encoding, UTF-16
  included (it used to look only for the plain text).
- Moving over reads game lists a game at a time and keeps only what it
  brings over, so a big list no longer needs many times its size in memory
  (a 17 MB list: 351 MB before, 8 MB now). Lists over 128 MB, nested deeper
  than 32 levels or with more than 5 million elements are refused, and so
  are lists with over 2,000 different tag or attribute names, a game with
  over 500 fields, a tag with over 16 attributes, or a tag, comment or text
  over 1 MB (each of those took 0.4 to 1.8 GB before; now a few MB).
- A play count of "inf" counts as 0 instead of stopping the move.
- Moving over from RomM skips values of the wrong kind (a list where a name
  should be), refuses an answer over 64 MB or nested too deeply, and gives
  up after 30 minutes.
- Game names that start like a spreadsheet formula (= + - @) are written
  with a ' in front in leftovers.csv, export.csv and the library CSV, so
  Excel doesn't run them. Arcadarr and The Vault take the ' off when they
  read the file back.
- A User opening or refreshing a page (Games, Platforms, Calendar, My
  account…) got a line of JSON instead of the page. Pages now load, and an
  admin page says it's for admins.
- An address with no page showed an empty page. It now says there's no page
  there, with a link to the library.
- A User's Dashboard showed System health, and System > Status answered
  them with the jobs and the database size. Both are for admins now.
- A removed person's old sign-in could open the account of the next person
  added, who got the same id and the same first session number. Each new
  person now starts at a random session number; only the account made from
  the password of before roles keeps 1, so its old sign-ins still work.
- Removing a companion file deleted it outright. It now goes to the
  recycle bin when one is set, like every other removed file, and only that
  file: a .cue or .m3u never takes the discs it lists with it. A companion
  in a read-only library folder stays.
- The game drawer's remove buttons deleted at once. Deleting a release now
  asks first and says its files stay; removing a companion file asks first
  and says the file is deleted from disk; a picture asks in place
  ("Remove? Yes, remove / Keep it").
- The Games **List** view showed posters anyway, and sorting by Added,
  Released, Size or Quality did nothing. List is now Overview and Table;
  Size and Quality aren't sort choices any more because a game can have
  several files.
- A request body holding NaN, Infinity or 1e999, or bytes that aren't text
  sent as anything but JSON, answered 500 on every route that takes one
  (sign-in included). The 422 answer now keeps only each error's place,
  message and type, at most 50 of them: it no longer repeats what was
  typed, so a mistyped sign-in doesn't send the password back either.
- Covers through Arcadarr also refuse IPv4 addresses carried in the other
  IPv6 forms, site-local IPv6 and addresses with control characters, and
  fetch names with accents by their ASCII form (from Requestarr).
- Patching a ROM wrote the patched file wherever its typed name pointed
  (`../`, a full path) and could replace the ROM itself. The name is now a
  plain file name beside the ROM, and never the ROM's own.
- Writing gamelist.xml read an existing file whole, though EmulationStation
  or a scraper may have written it. It's now checked like an imported
  gamelist first: one with a DOCTYPE or entities, or nested too deep, is
  left alone.
- Some answers repeated an error's own text, which can hold internal
  addresses or file paths: the health check's database error, a list or
  indexer registry that couldn't be reached, and failed gamelist writes
  and library scans. They now say what failed in words; the details are in
  the log.
- Browsing the indexer registry with no registry address set answered 502;
  it's 409 now (a setting is missing, no registry was asked).
- On a phone, System and Settings jumped down while loading: the setup and
  update notices arrived after the page. An admin's page now waits for
  them (at most 1.5 s).
- The CSP allowed live-update connections to any host (`ws: wss:`). It's
  `connect-src 'self'` now: the live updates are this site's own.
- A very deeply nested JSON answer from another app (RomM, an import list,
  a download client, an indexer, a metadata site, a TV) was refused only
  where Python happened to give up on it, and Python 3.15 reads it. Every
  answer from outside is now read with a nesting limit of its own (64).
- On a 360 px phone the Import page scrolled sideways: the Move from
  choices didn't wrap. They wrap now, in every language.
- The database steps failed on PostgreSQL (a 0 for a yes/no column, an
  SQLite-only question, ids that the next row would reuse). PostgreSQL
  still isn't offered: no release ships its driver yet.
- Reading another app's answer could take minutes on an unclosed string
  full of escaped quotes (a megabyte). The nesting count reads each byte
  once now.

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

**Security notices:** [GHSA-xrcw-mjgf-h298](https://github.com/mrjustinstudio/arcadarr/security/advisories/GHSA-xrcw-mjgf-h298)
(sign-in), [GHSA-rc8c-jh92-3r9q](https://github.com/mrjustinstudio/arcadarr/security/advisories/GHSA-rc8c-jh92-3r9q)
(large requests) and [GHSA-gp5x-xxgx-ppg4](https://github.com/mrjustinstudio/arcadarr/security/advisories/GHSA-gp5x-xxgx-ppg4)
(files outside their folders).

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
