#!/usr/bin/env bash
# Flip an Arcadarr deployment from private to public:
#
#   - GitHub repo visibility           private → public (refused unless every
#                                       commit is by the public identity)
#   - GHCR container package           private → public
#   - GitHub Pages publish source      gh-pages branch (idempotent)
#
# Usage:
#   scripts/make-public.sh [--owner OWNER] [--repo REPO] [--verify]
#
# Idempotent: re-running it on an already-public deployment is a no-op
# (each step checks current state first). Requires `gh` (logged in)
# and, for the verify step, `curl` + `shasum`.

set -uo pipefail

OWNER=""
REPO=""
VERIFY=false

while [ $# -gt 0 ]; do
  case "$1" in
    --owner)  OWNER="$2"; shift 2 ;;
    --repo)   REPO="$2";  shift 2 ;;
    --verify) VERIFY=true; shift ;;
    -h|--help)
      sed -n '2,15p' "$0"
      exit 0
      ;;
    *)
      printf 'Unknown arg: %s\n' "$1" >&2
      exit 2
      ;;
  esac
done

if ! command -v gh >/dev/null 2>&1; then
  printf 'gh CLI not installed. Install it from https://cli.github.com/ first.\n' >&2
  exit 2
fi

if ! gh auth status >/dev/null 2>&1; then
  printf 'gh CLI not logged in. Run `gh auth login` first.\n' >&2
  exit 2
fi

# Default owner/repo from current checkout.
if [ -z "$OWNER$REPO" ]; then
  if remote=$(gh repo view --json owner,name 2>/dev/null); then
    OWNER=${OWNER:-$(printf '%s' "$remote" | sed -n 's/.*"login":"\([^"]*\)".*/\1/p')}
    REPO=${REPO:-$(printf '%s'  "$remote" | sed -n 's/.*"name":"\([^"]*\)".*/\1/p')}
  fi
fi
OWNER=${OWNER:-mrjustinstudio}
REPO=${REPO:-arcadarr}

step() {
  printf '\033[1m▸ %s\033[0m\n' "$1"
}

ok() {
  printf '  \033[32m✓\033[0m %s\n' "$1"
}

skip() {
  printf '  \033[2m·\033[0m %s\n' "$1"
}

fail() {
  printf '  \033[31m✗\033[0m %s\n' "$1"
}

# ---------- Repo visibility ----------

step "Repo visibility (${OWNER}/${REPO})"
# A repo is only made public when every commit in it is by the public
# identity (scripts/public-tree.sh makes such a repo). The private working
# repo's history carries personal names, so it must never be flipped.
PUBLIC_EMAIL="${PUBLIC_EMAIL:-hello@mrjustin.studio}"
current=$(gh repo view "${OWNER}/${REPO}" --json visibility --jq .visibility 2>/dev/null || echo "")
others=""
if [ "$current" != "public" ]; then
  # Fails closed: if the history can't be read, nothing is flipped.
  if emails=$(gh api --paginate "/repos/${OWNER}/${REPO}/commits?per_page=100" \
                --jq '.[] | .commit.author.email, .commit.committer.email' 2>/dev/null); then
    others=$(printf '%s\n' "$emails" | grep -v -x -F -e "$PUBLIC_EMAIL" -e "noreply@github.com" \
             | grep -c . || true)
  else
    others="unknown"
  fi
fi
if [ "$current" = "public" ]; then
  skip "already public"
elif [ "$others" != "0" ]; then
  fail "refusing: ${others} commit identity(ies) other than ${PUBLIC_EMAIL} in the history (or it couldn't be read)."
  fail "Publish a fresh repo made with scripts/public-tree.sh instead (see docs/PUBLISHING.md)."
else
  if gh repo edit "${OWNER}/${REPO}" --visibility public --accept-visibility-change-consequences >/dev/null 2>&1; then
    ok "flipped to public"
  else
    fail "could not change visibility (do you own the repo?)"
  fi
fi

# ---------- GHCR package visibility ----------

step "GHCR package visibility (ghcr.io/${OWNER}/${REPO})"
# /user/packages works for personal accounts; /orgs/{org}/packages for orgs.
endpoint="/user/packages/container/${REPO}"
if ! gh api "$endpoint" >/dev/null 2>&1; then
  endpoint="/orgs/${OWNER}/packages/container/${REPO}"
fi
pkg=$(gh api "$endpoint" 2>/dev/null || echo "")
if [ -z "$pkg" ]; then
  skip "package not found yet (waiting for first push from release.yml)"
else
  visibility=$(printf '%s' "$pkg" | sed -n 's/.*"visibility":"\([^"]*\)".*/\1/p')
  if [ "$visibility" = "public" ]; then
    skip "already public"
  else
    if gh api -X PATCH "$endpoint" -f visibility=public >/dev/null 2>&1; then
      ok "flipped to public"
    else
      fail "could not change package visibility"
    fi
  fi
fi

# ---------- GitHub Pages ----------

step "GitHub Pages (gh-pages branch)"
pages=$(gh api "/repos/${OWNER}/${REPO}/pages" 2>/dev/null || echo "")
if [ -z "$pages" ]; then
  if gh api -X POST "/repos/${OWNER}/${REPO}/pages" \
       -F "source[branch]=gh-pages" -F "source[path]=/" >/dev/null 2>&1; then
    ok "Pages enabled on gh-pages"
  else
    fail "could not enable Pages — push the gh-pages branch first (release.yml does this on tag)"
  fi
else
  branch=$(printf '%s' "$pages" | sed -n 's/.*"branch":"\([^"]*\)".*/\1/p')
  if [ "$branch" = "gh-pages" ]; then
    skip "already publishing from gh-pages"
  else
    if gh api -X PUT "/repos/${OWNER}/${REPO}/pages" \
         -F "source[branch]=gh-pages" -F "source[path]=/" >/dev/null 2>&1; then
      ok "switched Pages source to gh-pages"
    else
      fail "could not switch Pages source"
    fi
  fi
fi

# ---------- Optional verify chain ----------

if [ "$VERIFY" = true ]; then
  printf '\n'
  step "Verifying release reachability"
  if [ -x "$(dirname "$0")/verify-release.sh" ]; then
    "$(dirname "$0")/verify-release.sh" --owner "$OWNER" --repo "$REPO"
    exit $?
  else
    fail "verify-release.sh not found alongside this script"
    exit 1
  fi
fi
