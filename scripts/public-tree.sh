#!/usr/bin/env bash
# Make the public copy of Arcadarr: a fresh git repo with one commit.
#
#   - takes the committed files at HEAD (never uncommitted edits)
#   - leaves out everything .public-exclude lists (gitignore patterns)
#   - optionally refuses if any file contains a word from a private
#     word list (names, server names) kept OUTSIDE the repo
#   - commits as the public identity, never your personal git name/email
#
# Usage:
#   scripts/public-tree.sh OUT_DIR [--check-words FILE] [--message MSG]
#
# Identity: PUBLIC_NAME / PUBLIC_EMAIL (default "Mr. Justin Studio"
# <hello@mrjustin.studio>). OUT_DIR must not exist yet, or be empty.
# Then push OUT_DIR to the new public repo. Never push this private
# repo's history: it carries personal names in its commits.

set -euo pipefail

OUT=""
WORDS=""
MESSAGE="Arcadarr"
PUBLIC_NAME="${PUBLIC_NAME:-Mr. Justin Studio}"
PUBLIC_EMAIL="${PUBLIC_EMAIL:-hello@mrjustin.studio}"

while [ $# -gt 0 ]; do
  case "$1" in
    --check-words) WORDS="$2"; shift 2 ;;
    --message)     MESSAGE="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,17p' "$0"
      exit 0
      ;;
    -*)
      printf 'Unknown option: %s\n' "$1" >&2
      exit 2
      ;;
    *)
      if [ -n "$OUT" ]; then
        printf 'Only one OUT_DIR, please.\n' >&2
        exit 2
      fi
      OUT="$1"; shift ;;
  esac
done

if [ -z "$OUT" ]; then
  sed -n '2,17p' "$0" >&2
  exit 2
fi

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"

if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT" 2>/dev/null)" ]; then
  printf '%s exists and is not empty.\n' "$OUT" >&2
  exit 2
fi
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"

# 1. The committed tree at HEAD.
git archive --format=tar HEAD | tar -x -C "$OUT"

# 2. Leave out what .public-exclude lists.
removed=0
if [ -f .public-exclude ]; then
  while IFS= read -r path; do
    [ -n "$path" ] || continue
    rm -f -- "$OUT/$path"
    removed=$((removed + 1))
  done < <(git ls-files --cached --ignored --exclude-from=.public-exclude)
  # Drop folders the removals left empty.
  find "$OUT" -mindepth 1 -type d -empty -delete
fi
printf 'Left out %d file(s) listed by .public-exclude.\n' "$removed"

# 3. The private word list (one word or regex per line, kept outside the
#    repo so the words themselves are never published).
if [ -n "$WORDS" ]; then
  if [ ! -f "$WORDS" ]; then
    printf 'Word list %s not found.\n' "$WORDS" >&2
    exit 2
  fi
  pattern="$(grep -v -e '^[[:space:]]*$' -e '^#' "$WORDS" | paste -sd'|' -)"
  if [ -n "$pattern" ] && grep -r -n -i -I -E -- "$pattern" "$OUT" >/dev/null; then
    printf 'Private words found in these files of the public tree:\n' >&2
    grep -r -n -i -I -E -l -- "$pattern" "$OUT" | sed "s|^$OUT/|  |" >&2
    exit 1
  fi
  printf 'Private word check: clean.\n'
fi

# 4. One commit, as the public identity.
cd "$OUT"
git init -q -b main
git config user.name "$PUBLIC_NAME"
git config user.email "$PUBLIC_EMAIL"
git add -A

# Keep the executable bit. On Windows (core.fileMode=false) `git add`
# records every file as 100644, and CI then fails with "Permission denied"
# on the scripts. Copy each 100755 mode from the private repo's HEAD.
EXEC_LIST="$(mktemp)"
git -C "$ROOT" ls-tree -r HEAD | awk '$1 == "100755" { sub(/^[^\t]*\t/, ""); print }' > "$EXEC_LIST"
while IFS= read -r path; do
  [ -n "$path" ] || continue
  if [ -f "$path" ]; then
    git update-index --chmod=+x -- "$path"
  fi
done < "$EXEC_LIST"
# Every executable file that made it into the tree must be 100755 here, and
# nothing else may be.
want_exec="$(while IFS= read -r p; do [ -f "$p" ] && printf '%s\n' "$p"; done < "$EXEC_LIST" | sort)"
have_exec="$(git ls-files -s | awk '$1 == "100755" { sub(/^[^\t]*\t/, ""); print }' | sort)"
rm -f "$EXEC_LIST"
if [ "$want_exec" != "$have_exec" ]; then
  printf 'File modes differ from the private repo.\nExpected executable:\n%s\nGot:\n%s\n' \
    "$want_exec" "$have_exec" >&2
  exit 1
fi
printf 'Executable files kept: %s.\n' "$(printf '%s' "$have_exec" | grep -c . || true)"

GIT_AUTHOR_NAME="$PUBLIC_NAME" GIT_AUTHOR_EMAIL="$PUBLIC_EMAIL" \
GIT_COMMITTER_NAME="$PUBLIC_NAME" GIT_COMMITTER_EMAIL="$PUBLIC_EMAIL" \
  git commit -q -m "$MESSAGE"

who="$(git log --format='%an <%ae>|%cn <%ce>' -1)"
want="$PUBLIC_NAME <$PUBLIC_EMAIL>|$PUBLIC_NAME <$PUBLIC_EMAIL>"
if [ "$who" != "$want" ]; then
  printf 'Commit identity is %s, expected %s.\n' "$who" "$want" >&2
  exit 1
fi

printf 'Public tree ready in %s: %s files, one commit by %s <%s>.\n' \
  "$OUT" "$(git ls-files | wc -l | tr -d ' ')" "$PUBLIC_NAME" "$PUBLIC_EMAIL"
printf 'Next: git -C %s remote add origin <public repo URL> && git -C %s push -u origin main\n' "$OUT" "$OUT"
