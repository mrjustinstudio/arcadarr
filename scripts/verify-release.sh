#!/usr/bin/env bash
# Release-reachability probes.
#
# Usage:
#   scripts/verify-release.sh [--owner OWNER] [--repo REPO] [--tag vX.Y.Z]
#                             [--token TOKEN]
#
# Two modes:
#   - Anonymous (default): "would a fresh user trying to install
#     Arcadarr right now succeed?" Use this on a public release.
#   - Authenticated (--token, $GH_TOKEN, $GITHUB_TOKEN, or `gh auth
#     token`): probes use a Bearer token, so a private release whose
#     artefacts have been published correctly will pass too. Use this
#     to confirm internal release health before you flip visibility.
#
# Exit code:
#   0  every probe passed
#   1  at least one probe failed (with a remediation hint)

set -uo pipefail

OWNER=""
REPO=""
TAG=""
TOKEN=""

while [ $# -gt 0 ]; do
  case "$1" in
    --owner) OWNER="$2"; shift 2 ;;
    --repo)  REPO="$2";  shift 2 ;;
    --token) TOKEN="$2"; shift 2 ;;
    --tag)   TAG="$2";   shift 2 ;;
    -h|--help)
      sed -n '2,18p' "$0"
      exit 0
      ;;
    *)
      printf 'Unknown arg: %s\n' "$1" >&2
      exit 2
      ;;
  esac
done

# Best-effort defaults from the local repo when arguments aren't given.
if [ -z "$OWNER$REPO" ] && command -v git >/dev/null 2>&1; then
  remote_url=$(git config --get remote.origin.url 2>/dev/null || true)
  if [ -n "$remote_url" ]; then
    case "$remote_url" in
      git@github.com:*)
        slug=${remote_url#git@github.com:}
        slug=${slug%.git}
        OWNER=${OWNER:-${slug%%/*}}
        REPO=${REPO:-${slug##*/}}
        ;;
      https://github.com/*)
        slug=${remote_url#https://github.com/}
        slug=${slug%.git}
        OWNER=${OWNER:-${slug%%/*}}
        REPO=${REPO:-${slug##*/}}
        ;;
    esac
  fi
fi

if [ -z "$TAG" ] && command -v git >/dev/null 2>&1; then
  TAG=$(git tag --list 'v*' --sort=-v:refname | head -n 1)
fi

OWNER=${OWNER:-mrjustinstudio}
REPO=${REPO:-arcadarr}
if [ -z "$TAG" ]; then
  # No tag yet: the version written in backend/arcadarr/__init__.py.
  TAG="v$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$(dirname "$0")/../backend/arcadarr/__init__.py")"
fi

# Resolve token from --token, env vars, or `gh auth token`. Empty
# means anonymous mode.
if [ -z "$TOKEN" ]; then
  TOKEN=${GH_TOKEN:-${GITHUB_TOKEN:-}}
fi
if [ -z "$TOKEN" ] && command -v gh >/dev/null 2>&1; then
  TOKEN=$(gh auth token 2>/dev/null || true)
fi

if [ -n "$TOKEN" ]; then
  MODE="authenticated"
else
  MODE="anonymous"
fi
printf 'Verifying %s/%s @ %s (%s)\n\n' "$OWNER" "$REPO" "$TAG" "$MODE"

PASS=0
FAIL=0

probe() {
  local label="$1"; shift
  local fix="$1"; shift
  printf '  %-46s' "$label"
  if "$@" >/dev/null 2>&1; then
    printf '\033[32mok\033[0m\n'
    PASS=$((PASS + 1))
  else
    printf '\033[31mfail\033[0m\n'
    [ -n "$fix" ] && printf '      ↳ %s\n' "$fix"
    FAIL=$((FAIL + 1))
  fi
}

# `curl` wrapper that adds Authorization when a token is set.
auth_curl() {
  if [ -n "$TOKEN" ]; then
    curl --silent --show-error --fail --location --max-time 30 \
         -H "Authorization: Bearer ${TOKEN}" "$@"
  else
    curl --silent --show-error --fail --location --max-time 30 "$@"
  fi
}

probe_url() {
  auth_curl -o /dev/null "$1"
}

# ---------- GHCR multi-arch manifest ----------

GHCR_TOKEN_URL="https://ghcr.io/token?scope=repository:${OWNER}/${REPO}:pull&service=ghcr.io"
# Image tags have no "v" (git tag v0.12.0 is image 0.12.0).
GHCR_MANIFEST_URL="https://ghcr.io/v2/${OWNER}/${REPO}/manifests/${TAG#v}"

ghcr_check() {
  local token_response bearer
  if [ -n "$TOKEN" ]; then
    # Basic-auth the token exchange with the user's PAT so private
    # packages return a usable bearer.
    token_response=$(curl --silent --max-time 30 -u "x:${TOKEN}" "$GHCR_TOKEN_URL")
  else
    token_response=$(curl --silent --max-time 30 "$GHCR_TOKEN_URL")
  fi
  bearer=$(printf '%s' "$token_response" | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')
  [ -n "$bearer" ] || return 1
  local body
  body=$(curl --silent --max-time 30 \
              -H "Authorization: Bearer ${bearer}" \
              -H "Accept: application/vnd.oci.image.index.v1+json,application/vnd.docker.distribution.manifest.list.v2+json" \
              "$GHCR_MANIFEST_URL")
  printf '%s' "$body" | grep -q 'amd64' && \
  printf '%s' "$body" | grep -q 'arm64'
}
if [ -n "$TOKEN" ]; then
  GHCR_HINT="Check that the docker job ran AND your token has read:packages (run: gh auth refresh -s read:packages)."
else
  GHCR_HINT="Check that the docker job in release.yml ran and pushed both archs."
fi
probe "GHCR multi-arch manifest exists" "$GHCR_HINT" ghcr_check

# ---------- Helm chart-repo index ----------
#
# We probe the raw blob on the gh-pages branch rather than the
# Pages-served URL: Pages on private repos isn't anonymously
# reachable, while raw.githubusercontent.com honours the Bearer token.
# In authenticated mode this proves "the chart was published"; in
# anonymous mode against a public repo, the raw URL still works.

HELM_INDEX_URL="https://raw.githubusercontent.com/${OWNER}/${REPO}/gh-pages/index.yaml"
probe "Helm chart-repo index reachable" \
      "Check that the helm job in release.yml ran and pushed gh-pages." \
      probe_url "$HELM_INDEX_URL"

# ---------- Release + sdist (via the API so private repos work too) ----------
#
# github.com/<owner>/<repo>/releases/... is the user-facing HTML route
# and requires session-cookie auth on private repos. The API at
# api.github.com/repos/.../releases/tags/<tag> accepts a PAT and is
# also fine to hit anonymously for public repos.

RELEASE_API_URL="https://api.github.com/repos/${OWNER}/${REPO}/releases/tags/${TAG}"
# Python writes a beta's version its own way: 0.12.0-beta.1 is 0.12.0b1.
SDIST_VERSION=$(printf '%s' "${TAG#v}" | sed -E 's/-alpha\.?/a/; s/-beta\.?/b/; s/-rc\.?/rc/')
SDIST_NAME="${REPO}-${SDIST_VERSION}.tar.gz"
HOMEBREW_FORMULA_URL="https://raw.githubusercontent.com/${OWNER}/homebrew-${REPO}/main/Formula/${REPO}.rb"

# Cache the release JSON so multiple probes can re-use it.
RELEASE_JSON=$(auth_curl "$RELEASE_API_URL" 2>/dev/null || true)

probe "Release published" \
      "Check that the tag is pushed and a Release entry exists." \
      sh -c '[ -n "${1:-}" ] && printf %s "$1" | grep -q "\"tag_name\""' _ "$RELEASE_JSON"

# Find the sdist asset id from the cached release JSON.
sdist_check() {
  [ -n "$RELEASE_JSON" ] || return 1
  local asset_id
  asset_id=$(printf '%s' "$RELEASE_JSON" \
             | python3 -c "import sys,json
data=json.load(sys.stdin)
for a in data.get('assets',[]):
    if a.get('name')=='${SDIST_NAME}':
        print(a.get('id',''))
        break")
  [ -n "$asset_id" ] || return 1
  if [ -n "$TOKEN" ]; then
    curl --silent --show-error --fail --location --max-time 60 \
         -H "Authorization: Bearer ${TOKEN}" \
         -H "Accept: application/octet-stream" \
         "https://api.github.com/repos/${OWNER}/${REPO}/releases/assets/${asset_id}" \
         -o /dev/null
  else
    # Anonymous access uses the public download URL.
    curl --silent --show-error --fail --location --max-time 60 \
         "https://github.com/${OWNER}/${REPO}/releases/download/${TAG}/${SDIST_NAME}" \
         -o /dev/null
  fi
}
probe "Source sdist downloadable" \
      "Confirm the sdist job in release.yml uploaded ${SDIST_NAME}." \
      sdist_check

# ---------- Homebrew formula sha256 vs sdist ----------

formula_check() {
  local formula formula_sha asset_id sdist_sha
  formula=$(auth_curl "$HOMEBREW_FORMULA_URL") || return 1
  formula_sha=$(printf '%s' "$formula" | grep -E '^[[:space:]]*sha256' | head -n 1 \
               | sed -E 's/.*"([0-9a-f]{64})".*/\1/')
  [ -n "$formula_sha" ] || return 1

  if [ -n "$TOKEN" ] && [ -n "$RELEASE_JSON" ]; then
    asset_id=$(printf '%s' "$RELEASE_JSON" \
               | python3 -c "import sys,json
data=json.load(sys.stdin)
for a in data.get('assets',[]):
    if a.get('name')=='${SDIST_NAME}':
        print(a.get('id',''))
        break")
    [ -n "$asset_id" ] || return 1
    sdist_sha=$(curl --silent --show-error --fail --location --max-time 120 \
                     -H "Authorization: Bearer ${TOKEN}" \
                     -H "Accept: application/octet-stream" \
                     "https://api.github.com/repos/${OWNER}/${REPO}/releases/assets/${asset_id}" \
                | shasum -a 256 | awk '{print $1}')
  else
    sdist_sha=$(curl --silent --show-error --fail --location --max-time 120 \
                     "https://github.com/${OWNER}/${REPO}/releases/download/${TAG}/${SDIST_NAME}" \
                | shasum -a 256 | awk '{print $1}')
  fi
  [ -n "$sdist_sha" ] || return 1
  [ "$formula_sha" = "$sdist_sha" ]
}
# The tap is optional: release.yml skips it without HOMEBREW_TAP_DEPLOY_KEY,
# so only check it when the tap repo exists. A pre-release (hyphenated tag)
# never moves the formula, so there is nothing to compare.
case "$TAG" in
  *-*) printf '  -  Homebrew formula: skipped (%s is a pre-release)\n' "$TAG" ;;
  *)
if auth_curl "https://api.github.com/repos/${OWNER}/homebrew-${REPO}" >/dev/null 2>&1; then
  probe "Homebrew formula sha256 == sdist" \
        "The homebrew-tap-sync job in release.yml needs to bump and commit the formula." \
        formula_check
else
  printf '  -  Homebrew formula: skipped (no %s/homebrew-%s repo)\n' "$OWNER" "$REPO"
fi
    ;;
esac

# ---------- Summary ----------

printf '\n%s passed · %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
