<!-- Thanks for contributing. A few things up front:

1. Read CONTRIBUTING.md if this is your first PR.
2. Don't open PRs for things in BACKLOG.md "Future seams (not v1)" without
   discussing first.
3. Keep diffs focused — one PR per concern.
-->

## What this changes

<!-- One paragraph. The "why", not the "what" — the diff already shows the what. -->

## How to test

- [ ] `pytest` passes (`backend/`, full suite, ~600 tests)
- [ ] `ruff check arcadarr` passes (or warnings unchanged from main)
- [ ] `npm test` passes (`frontend/`)
- [ ] Manually exercised the feature in a browser if it has UI

## Checklist

- [ ] I have read `CONTRIBUTING.md`
- [ ] If this is a bug fix, there's a regression test
- [ ] If this is a new integration (provider/client/notifier), it follows
      the existing Protocol + registry + settings allowlist pattern
- [ ] No secrets, real keys, or personal paths in the diff
- [ ] No new top-level dependencies (or, if there is one, it's justified
      in the description)

## Screenshots

<!-- If UI-facing — before/after. Otherwise delete this section. -->
