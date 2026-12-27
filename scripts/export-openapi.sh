#!/usr/bin/env sh
# Rewrite docs/openapi.json from the running app's routes.
#   scripts/export-openapi.sh          write it
#   scripts/export-openapi.sh --check  exit 1 if it is out of date
set -eu
cd "$(dirname "$0")/../backend"
exec python -m arcadarr.openapi_public "$@"
