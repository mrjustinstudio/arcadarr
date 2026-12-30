# Contributing to Arcadarr

Thanks for considering a contribution. This file covers the day-to-day:
how to run things locally, what we look for in PRs, and what kinds of
changes we won't accept.

## Quick start

```sh
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
arcadarr                  # serves on :6502
pytest                    # full suite (~1,800 tests)
python ../scripts/split_tests.py  # the same tests as 6 processes at once, about 6x faster
ruff check arcadarr       # lint
ruff format arcadarr      # format

# Frontend
cd frontend
npm install
npm run dev               # :5173, proxies /api to :6502
npm test                  # vitest
npm run lint              # ESLint
npm run build             # writes to backend/arcadarr/static
npm run e2e               # Playwright e2e (boots backend itself)
```

The deeper checks (secret scan, Semgrep, image scan, route guards, API fuzzer,
ZAP, browser journeys with axe, Lighthouse) run in
`.github/workflows/quality.yml` against a throwaway copy; CodeQL and the package
audits run in `.github/workflows/security.yml`. The browser tools
live in `quality/`, apart from the app; `backend/tests/test_quality_workflow.py`
keeps every tool pinned.

## Pre-commit hook (optional, recommended)

After cloning, install the [`pre-commit`](https://pre-commit.com)
framework's hooks so unformatted commits never reach `main`:

```sh
pip install pre-commit
pre-commit install
```

What runs on every `git commit`:

- `ruff check --fix` and `ruff-format` against `backend/arcadarr/`
- Trailing-whitespace, EOF-newline, merge-conflict-marker, large-file
  checks
- YAML / JSON / TOML validity

To run all hooks across the repo (without committing):

```sh
pre-commit run --all-files
```

To skip the hooks for one commit (don't make a habit of it):

```sh
git commit --no-verify ...
```

## Running tests against your changes

- Backend tests live in `backend/tests/` as `test_*.py`. A fresh in-memory
  SQLite DB is created per test via `conftest.py`.
- Frontend tests live alongside source as `*.test.{js,jsx}`.
- Always run the **full** backend suite before opening a PR. Many tests
  share fixtures (lifespan-seeded platforms, etc.) and a passing module
  in isolation isn't enough.

## What we welcome

- **Bug fixes** — with a regression test that fails before the fix.
- **New metadata providers** — implement the `MetadataProvider` Protocol
  in `metadata/base.py`, register in `metadata/__init__.py::SEARCH_CHAIN`,
  add a settings allowlist entry, gate `from_config()` on key presence.
- **New download clients** — implement the `DownloadClient` Protocol in
  `download/base.py`, register in `download/__init__.py::CLIENTS`.
- **New notification channels** — same pattern: protocol + registry +
  settings keys.
- **Cardigann YAML indexers** — open them as PRs to
  `mrjustinstudio/community-indexers`, not to the main repo.
- **UI polish + a11y improvements** — frontend code lives in
  `frontend/src/`, themes in `frontend/src/themes/`.
- **Docs and screenshots.**

## What we won't merge

- **Multi-user auth.** Out of scope for v1; a deliberate architectural
  decision. The schema is multi-user-ready as a seam, but we don't
  accept partial UI for it.
- **Bundled ROMs, dat files, or copyrighted artwork.** Operators bring
  their own.
- **Half-built features.** A clean seam (Protocol + registry) yes;
  a half-implemented pipeline no.
- **Premature abstractions.** Three similar lines beats a wrong base class.
- **Dependencies for things stdlib already does.** We use `httpx`,
  `cryptography`, `pydantic`, `sqlalchemy`, `fastapi`. The bar for adding
  a new top-level dep is high.

## Style

- **Python**: ruff-formatted, ~110-char lines, type hints on public
  surfaces. Run `ruff format` before opening a PR.
- **JS/JSX**: 2-space indent, double quotes, no trailing commas in JSX
  props.
- **Comments**: explain *why*, not *what*. Default to writing none. Code
  changes that are pure renames or moves should leave comments alone.
- **Commit messages**: imperative present tense, ≤ 72 chars subject. The
  body explains the *why*, not the *what*.

## Architectural invariants

These are load-bearing — read `CLAUDE.md` if you're touching them:

- `Game.status` is **derived**. Always go through
  `services.game_status.recompute()` rather than setting it directly.
- Background loops cancel cleanly on shutdown. No `while True` without
  a `try / except CancelledError: raise` clause.
- The `Setting` table is a flat key/value store; `api/settings.py`'s
  `WRITABLE_KEYS` is the allowlist for PUT and `SECRET_KEYS` controls
  GET masking. Never bypass either.
- Arcadarr **must remain useful** with any combination of integrations
  absent — no Prowlarr, no dat files, no metadata key, no download
  client. Test the unconfigured path.
- `notifications.emit()` is fire-and-forget. Pass primitive types only;
  the task may run after the originating session closes.

## Releasing

Tags `vX.Y.Z` trigger `release.yml`. Don't tag yourself — open a PR,
get it reviewed, and a maintainer will tag once merged. The version is
written once, in `backend/arcadarr/__init__.py`; bump it (and the
CHANGELOG) before tagging, or `release.yml` refuses the tag. After release,
`scripts/verify-release.sh` confirms artifact reachability.

## Reporting security issues

Do **not** open a public issue for security reports. See `SECURITY.md`.

## License

By contributing, you agree your contributions will be licensed under
GPL-3.0-or-later (the project's license).
