#!/bin/sh
# Start Arcadarr as PUID:PGID, the way the *arr images do.
#
# PUID / PGID: the user and group that own your data and ROM folders
# (default 1000:1000). PUID=0 keeps running as root, like images before
# 0.11. UMASK (default 022) sets the permissions of new files.
set -e

PUID="${PUID:-1000}"
PGID="${PGID:-1000}"
UMASK="${UMASK:-022}"
DATA_DIR="${ARCADARR_DATA_DIR:-/data}"

umask "$UMASK"

# Started with --user, or as root on purpose: nothing to switch.
if [ "$(id -u)" != "0" ] || [ "$PUID" = "0" ]; then
    exec "$@"
fi

mkdir -p "$DATA_DIR"
# Images before 0.11 ran as root, so an existing data folder belongs to
# root. Hand it to PUID:PGID once (only when something in it isn't theirs).
if [ -n "$(find "$DATA_DIR" \( ! -user "$PUID" -o ! -group "$PGID" \) -print -quit 2>/dev/null)" ]; then
    echo "arcadarr: giving $DATA_DIR to $PUID:$PGID"
    chown -R "$PUID:$PGID" "$DATA_DIR"
fi

# The ROM library is never changed here: it can be large and shared with
# other apps. Only warn when PUID:PGID can't write to it.
LIB="${ARCADARR_LIBRARY_DIR:-}"
if [ -n "$LIB" ] && [ -d "$LIB" ]; then
    if ! setpriv --reuid="$PUID" --regid="$PGID" --clear-groups test -w "$LIB"; then
        echo "arcadarr: warning: $PUID:$PGID can't write to $LIB; set PUID/PGID to the folder's owner"
    fi
fi

export HOME="$DATA_DIR"
exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups -- "$@"
