#!/usr/bin/env bash
# Build a markdown release-notes blob from `git log <prev-tag>..<tag>`.
# Used by .github/workflows/release.yml's softprops/action-gh-release
# step via `body_path:`.
#
# Usage:
#   scripts/release-notes.sh [TAG]   (defaults to current ref)
#
# Output goes to stdout.

set -euo pipefail

TAG="${1:-${GITHUB_REF_NAME:-}}"
if [ -z "$TAG" ]; then
  TAG=$(git describe --tags --abbrev=0 2>/dev/null || echo "")
fi

# Find the previous tag (if any). When this is the first tag, fall
# back to the empty tree so we list the whole history.
PREV=$(git describe --tags --abbrev=0 "${TAG}^" 2>/dev/null || true)
if [ -z "$PREV" ]; then
  RANGE=""
  RANGE_DISPLAY="initial release"
else
  RANGE="${PREV}..${TAG}"
  RANGE_DISPLAY="${PREV} → ${TAG}"
fi

printf '## What changed (%s)\n\n' "$RANGE_DISPLAY"

# Subject lines, prefixed with — for readability. Skip merges.
if [ -z "$RANGE" ]; then
  git log "$TAG" --no-merges --pretty=format:'- %s'
else
  git log "$RANGE" --no-merges --pretty=format:'- %s'
fi

printf '\n\n---\n\nDocker image: `ghcr.io/%s:%s`\n' "${GITHUB_REPOSITORY:-mrjustinstudio/arcadarr}" "${TAG#v}"
printf '\nFull diff: https://github.com/%s/compare/%s...%s\n' \
  "${GITHUB_REPOSITORY:-mrjustinstudio/arcadarr}" \
  "${PREV:-${TAG}}" "$TAG"
