# Backlog

Tracking what's planned but not yet implemented. Shipped milestones move
into `CHANGELOG.md`.

## Where things stand (0.11.0 beta)

0.11.0 is the first public release. Everything in the README's feature
list is in it. See `CHANGELOG.md`.

## Before 1.0

- [ ] A few weeks of public use, and the bugs that turns up
- [ ] Drag-and-drop to add games on the Collections page (today: add from
      the game's panel)
- [ ] RetroAchievements badge on game cards (the game panel has it)
- [ ] Settings UI for a custom folder template, and for the backup
      passphrase and webhook (API only today)
- [ ] Ghost theme: the game panel is see-through, so the page shows behind
      its text; on a phone the panel scrolls sideways
- [ ] The Games page's "Platform" drop-down does the same job as the
      Systems button: keep one

Done since this list was written: Collections and Franchises pages,
Monitor Rules editor, quality presets, Indexer Health, release picker,
companion files, artwork, patch apply, registry browser, webhook editor,
lists import/export, `game_status.recompute()`, and a clean `ruff check`.

## After release

- Screenshots for games without box art on RetroCouch and in
  `gamelist.xml` (web app only today)
- The RetroCouch Apple TV app's public release (separate project)
- See `docs/PLATFORMS.md` (Windows, macOS, FreeBSD builds) and
  `docs/PROWLARR-SYNC.md` (Prowlarr app sync)

### Docs
- [x] Screenshots in README (Dashboard, Library, Game drawer, Settings,
      Wizard) — captured by Playwright; refreshed on demand via
      `npm run e2e:screenshots`
- [x] `docs/` directory with extended setup guides for the most common
      device profiles (Retroid Pocket, MiSTer, RetroPie, Steam Deck)
- [x] Trash Guides-style indexer + quality-profile recommendations doc
- [x] `docs/architecture.md` — eight background loops, Protocol +
      registry pattern, Setting key/value store, recompute() lifecycle
- [x] `docs/auth.md` — forms-auth + named API keys + rate limiting
- [x] `docs/backup.md` — encrypted-backup format, decrypt script
- [x] `docs/migrating-to-postgres.md` — moving an existing SQLite
      install onto ARCADARR_DATABASE_URL

### Testing
- [x] Frontend test coverage beyond the a11y smoke (now 20 vitest
      tests across pages + Settings panes)
- [x] End-to-end Playwright run of the setup wizard
- [x] Postgres CI matrix entry

## Future seams (not v1)

These have clean interfaces in place; implementation is deliberately
deferred. Don't accept PRs that half-build any of them.

- **Multi-user auth** — schema-ready, UI omitted. Single-operator-first.
- **Browser-based ROM streaming** (EmulatorJS integration) — likely a
  separate companion app, not core.
- **Overseerr-style request portal** — separate app that talks to
  Arcadarr's API.
- **"The Vault" console-timeline microsite** — separate project.

## Community indexer registry

Arcadarr ships with no registry. A shared one (a separate repo with a
`registry.json`) may come later; it would need:

- [ ] A policy for which indexers it lists
- [ ] CONTRIBUTING.md explaining the YAML format + checksum process
- [ ] CI workflow that lints YAML files on PR
