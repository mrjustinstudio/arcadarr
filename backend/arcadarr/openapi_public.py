"""The public API description: ``docs/openapi.json``.

FastAPI describes every route the web app uses. Outside apps (request
apps, dashboards, scripts) need far fewer, with summaries that say what
each one is for and how to sign in. ``build_spec`` takes the app's own
OpenAPI document, keeps only the routes in ``PUBLIC``, writes our
summaries over FastAPI's generated ones, drops schemas nothing uses and
adds the auth schemes.

    python -m arcadarr.openapi_public            # rewrite docs/openapi.json
    python -m arcadarr.openapi_public --check    # exit 1 if it is stale

``tests/test_openapi_public.py`` runs the same check, so CI fails when a
route changes and the file isn't regenerated.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

# Repo root / docs / openapi.json (this file is backend/arcadarr/...).
DEFAULT_OUT = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"

# Kept fixed so the file only changes when the API does, not on every
# commit (the package version comes from git).
API_VERSION = "1"

DESCRIPTION = """\
Arcadarr's API for outside apps: request apps, dashboards, home-automation
and scripts. It is the same API the web app uses; only the routes an outside
app needs are listed here.

## Authentication

Every route needs an API key once sign-in is turned on (Settings > Security).
Make a named key for each app under **Settings > Security > Named API keys**
and send it either way:

- header: `X-Api-Key: <key>` (preferred)
- query string: `?api_key=<key>`, for clients that can't set headers
  (calendar apps, some webhooks)

A browser that signed in on the login page is recognised by its session
cookie instead. With sign-in turned off (the default on a fresh install)
requests work without a key, but sending one anyway is harmless and keeps the
app working when sign-in is turned on later.

Always open, even with sign-in on: `GET /api/system/health` and
`GET /api/security/status`.

A missing or wrong key gets `401` with `{"detail": "Authentication required"}`.
Each key may make 60 requests a minute; past that the answer is `429` with a
`Retry-After` header.

## Conventions

- JSON in and out, except where a route says otherwise (covers, gamelists,
  the calendar feed, metrics).
- Lists take `limit` and `offset` where they can be long.
- A game's `status` is one of `wanted`, `grabbing`, `downloading`,
  `importing`, `owned`, `unmonitored`. It is worked out by Arcadarr; change
  `monitored` instead of setting it.
"""

TAGS = [
    {"name": "Games", "description": "The library: games, their files and searches."},
    {"name": "Platforms", "description": "Systems (NES, PlayStation, ...) and per-system exports."},
    {"name": "Library folders", "description": "The folders ROMs are kept in, and where new games go."},
    {"name": "Activity", "description": "Wanted list, download queue, history, blocklist, calendar."},
    {"name": "Search", "description": "Find games in the library and in metadata sources."},
    {"name": "Discover", "description": "Suggested games, collections and franchises."},
    {"name": "Lists", "description": "Bring a game list in or take it out."},
    {"name": "System", "description": "Health, version, background jobs and configuration status."},
    {"name": "Webhooks", "description": "Let other apps trigger Arcadarr."},
]

# (method, path) -> (tag, summary, description). Only these are published.
PUBLIC: dict[tuple[str, str], tuple[str, str, str]] = {
    # ---- Games
    ("get", "/api/games"): (
        "Games",
        "List games",
        "Games in the library, by title. Filter by `platform` (slug), `status`, "
        "`monitored` or a title search `q`. Paged with `limit` / `offset`; the "
        "`X-Total-Count` header carries the total.",
    ),
    ("post", "/api/games"): (
        "Games",
        "Add a game",
        "Add a game to the library, usually from a metadata search result "
        "(`GET /api/metadata/search`). It is monitored by default, so it joins the "
        "wanted list and is searched for on the next sweep. Optional `library_folder_id` "
        "(from `GET /api/library-folders`) picks the folder its files go to.",
    ),
    ("get", "/api/library-folders"): (
        "Library folders",
        "List library folders",
        "The folders ROMs are kept in, with free space, whether each can be reached "
        "(`online`) and whether it's read-only. `defaults` says where new games go: "
        "`default` (a folder id) and `systems` (system slug to folder id). A game's "
        "`library_folder_id` comes first, then its system's, then the default.",
    ),
    ("get", "/api/games/{game_id}"): (
        "Games",
        "Get a game",
        "One game with its details, editions (the files Arcadarr has) and status.",
    ),
    ("patch", "/api/games/{game_id}"): (
        "Games",
        "Change a game",
        "Change fields such as `monitored`, `title`, `library_folder_id` or `field_locks` "
        "(fields a metadata refresh must not overwrite). Send only the fields to change.",
    ),
    ("delete", "/api/games/{game_id}"): (
        "Games",
        "Remove a game",
        "Remove the game from the library and its cached cover. ROM files on disk are left alone.",
    ),
    ("get", "/api/games/{game_id}/cover"): (
        "Games",
        "Cover image",
        "The game's box art as an image. Redirects to `GET /api/covers` with the "
        "remote cover while the local copy is still downloading; `404` when there is none.",
    ),
    ("get", "/api/covers"): (
        "Games",
        "A cover, through Arcadarr",
        "The picture at `url` (a search result's `cover_url`), fetched by Arcadarr so the "
        "viewer's browser never visits the metadata site. Only http and https on their usual "
        "ports, only from the public internet (every redirect checked too, at most 3), only "
        "JPEG, PNG, WebP, GIF or AVIF judged by its bytes, at most 10 MB. `400` when Arcadarr "
        'won\'t fetch the address, `502` when no picture came; both say only "No picture."',
    ),
    ("post", "/api/games/bulk"): (
        "Games",
        "Change many games",
        "Monitor, unmonitor or delete several games in one call.",
    ),
    ("post", "/api/games/{game_id}/refresh"): (
        "Games",
        "Refresh details",
        "Fetch the game's details again from its metadata source. Locked fields are kept.",
    ),
    ("post", "/api/games/{game_id}/search"): (
        "Games",
        "Search and grab now",
        "Search the indexers for this game now and grab the best release, as the "
        "automatic search would. Returns at once; the search runs after.",
    ),
    ("get", "/api/games/{game_id}/files"): (
        "Games",
        "Game files",
        "The files Arcadarr has for the game and the releases they came from.",
    ),
    ("get", "/api/games/{game_id}/search-indexers"): (
        "Games",
        "Search indexers (no grab)",
        "Releases the indexers have for this game, with size, seeders and region. Nothing is grabbed.",
    ),
    # ---- Platforms
    ("get", "/api/platforms"): (
        "Platforms",
        "List platforms",
        "Every system with its slug, names, folder name, file extensions, region order and game count.",
    ),
    ("get", "/api/platforms/{slug}"): ("Platforms", "Get a platform", "One system by slug."),
    ("get", "/api/platforms/{slug}/gamelist.xml"): (
        "Platforms",
        "EmulationStation gamelist",
        "An EmulationStation / ES-DE `gamelist.xml` for the system, built from "
        "Arcadarr's details. Drop it next to the ROMs.",
    ),
    ("get", "/api/platforms/{slug}/completeness"): (
        "Platforms",
        "Set completeness",
        "Every game in the system's No-Intro / Redump list, marked owned, wanted or "
        "missing. `regions` and `include` are comma-separated filters.",
    ),
    # ---- Activity
    ("get", "/api/wanted"): (
        "Activity",
        "Wanted list",
        "Monitored games that have no file yet. Paged with `limit` / `offset`.",
    ),
    ("get", "/api/queue"): (
        "Activity",
        "Download queue",
        "Downloads in progress in the download client, with progress and the game each belongs to.",
    ),
    ("delete", "/api/queue/{info_hash}"): (
        "Activity",
        "Remove a download",
        "Remove a download from the client. `delete_files=true` also deletes what it downloaded.",
    ),
    ("get", "/api/history"): (
        "Activity",
        "History",
        "Grabs and imports, newest first. Filter by `game_id` or `status`.",
    ),
    ("get", "/api/blocklist"): (
        "Activity",
        "Blocklist",
        "Releases Arcadarr won't grab again, with the reason.",
    ),
    ("delete", "/api/blocklist/{entry_id}"): (
        "Activity",
        "Unblock a release",
        "Remove a release from the blocklist so it can be grabbed again.",
    ),
    ("get", "/api/calendar"): (
        "Activity",
        "Release calendar",
        "Release dates of library games between `days_back` and `days_ahead` from today.",
    ),
    ("get", "/api/calendar/feed.ics"): (
        "Activity",
        "Calendar feed (iCal)",
        "The same dates as an iCalendar feed to subscribe to. Calendar apps can't "
        "send headers, so pass the key as `?api_key=` when sign-in is on.",
    ),
    # ---- Search
    ("get", "/api/search"): (
        "Search",
        "Search everything",
        "Search the library by title, and with `include_metadata=true` the metadata "
        "sources too, in one list.",
    ),
    ("get", "/api/metadata/search"): (
        "Search",
        "Search metadata sources",
        "Look a title up in IGDB, TheGamesDB, MobyGames and ScreenScraper (those "
        "with keys). Each result can be sent to `POST /api/games`.",
    ),
    ("get", "/api/metadata/lookup"): (
        "Search",
        "Look up one game",
        "One game by metadata source and id, plus the library's copy of it if "
        "there is one. Lets a request app re-read a result it stored.",
    ),
    # ---- Discover
    ("get", "/api/discover"): (
        "Discover",
        "Suggested games",
        "New and upcoming games found by the discovery job.",
    ),
    ("post", "/api/discover/{discover_id}/add"): (
        "Discover",
        "Add a suggestion",
        "Add a suggested game to the library.",
    ),
    ("get", "/api/collections"): ("Discover", "Collections", "Your collections of games."),
    ("get", "/api/franchises"): ("Discover", "Franchises", "Franchises and how many games each has."),
    # ---- Lists
    ("get", "/api/lists/export"): (
        "Lists",
        "Export the library",
        "The library as JSON (`fmt=json`) or CSV (`fmt=csv`). `monitored_only=true` "
        "leaves out unmonitored games.",
    ),
    ("post", "/api/lists/import"): (
        "Lists",
        "Import a list",
        "Add games from a JSON list (the export's format). Matches existing games "
        "and never deletes. `dry_run` previews without writing.",
    ),
    # ---- System
    ("get", "/api/system/health"): (
        "System",
        "Health",
        "Database and disk checks. `low_space` is set under 1 GB free. Open without "
        "a key, for uptime monitors.",
    ),
    ("get", "/api/system/version"): ("System", "Version", "The running version."),
    ("get", "/api/security/status"): (
        "System",
        "Sign-in status",
        "Whether sign-in is required and whether this request is signed in. Open without a key.",
    ),
    ("get", "/api/system/loops"): (
        "System",
        "Background jobs",
        "Each background job (queue watcher, grab sweep, discovery, rescan, backup, "
        "...) with its interval, last run, next run and last result.",
    ),
    ("post", "/api/system/loops/{name}/run"): (
        "System",
        "Run a background job now",
        "Run one job once and return what it did. `name` as listed by `GET /api/system/loops`.",
    ),
    ("get", "/api/system/audit/issues"): (
        "System",
        "Library problems",
        "Files that went missing or changed size, found by the library audit.",
    ),
    ("get", "/api/system/dats"): (
        "System",
        "Loaded dat files",
        "The No-Intro and Redump dat files loaded, with how many games each holds.",
    ),
    ("get", "/api/import/library-scan"): (
        "System",
        "Library scan progress",
        "Progress of the current or last library scan, and the system folders a scan would read or skip.",
    ),
    ("post", "/api/import/library-scan"): (
        "System",
        "Start a library scan",
        "Add the ROMs already in the library folder where they are. Nothing is moved, copied or renamed.",
    ),
    ("get", "/api/indexers"): (
        "System",
        "Indexers",
        "Prowlarr and the YAML indexers, and whether each is set up.",
    ),
    ("get", "/api/indexers/health"): (
        "System",
        "Indexer health",
        "Successes, failures and response time per indexer.",
    ),
    ("get", "/api/download-clients"): (
        "System",
        "Download clients",
        "Each download client, whether it is set up and which one is active.",
    ),
    ("get", "/api/notifications"): (
        "System",
        "Notification channels",
        "Each notification channel and whether it is set up.",
    ),
    ("get", "/api/quality"): ("System", "Quality profiles", "All quality profiles."),
    ("get", "/api/quality/{profile_id}"): ("System", "Get a quality profile", "One quality profile."),
    ("get", "/metrics"): (
        "System",
        "Prometheus metrics",
        "Library counts by platform and status, editions by verification, library "
        "size and grab counts, in Prometheus text format.",
    ),
    # ---- Webhooks
    ("post", "/api/webhooks/incoming/{name}"): (
        "Webhooks",
        "Receive a webhook",
        "Trigger the action set up for webhook `name` in Settings > Integrations "
        "(for example run the grab sweep). Needs that webhook's token as "
        "`X-Webhook-Token` or `?token=`, plus the API key when sign-in is on.",
    ),
}

SECURITY_SCHEMES = {
    "ApiKeyHeader": {
        "type": "apiKey",
        "in": "header",
        "name": "X-Api-Key",
        "description": "A named key from Settings > Security.",
    },
    "ApiKeyQuery": {
        "type": "apiKey",
        "in": "query",
        "name": "api_key",
        "description": "The same key, for clients that can't set headers.",
    },
    "SessionCookie": {
        "type": "apiKey",
        "in": "cookie",
        "name": "arcadarr_session",
        "description": "Set by the login page; for browsers.",
    },
}

OPEN_ROUTES = {("get", "/api/system/health"), ("get", "/api/security/status")}


def _refs(obj: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        ref = obj.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            found.add(ref.rsplit("/", 1)[1])
        for v in obj.values():
            found |= _refs(v)
    elif isinstance(obj, list):
        for v in obj:
            found |= _refs(v)
    return found


def build_spec(full: dict[str, Any]) -> dict[str, Any]:
    """Cut the app's full OpenAPI document down to the public one."""
    full = copy.deepcopy(full)
    missing = [f"{m.upper()} {p}" for (m, p) in PUBLIC if m not in full["paths"].get(p, {})]
    if missing:
        raise KeyError(f"public routes not in the app: {', '.join(missing)}")

    paths: dict[str, Any] = {}
    for (method, path), (tag, summary, description) in PUBLIC.items():
        op = full["paths"][path][method]
        op["tags"] = [tag]
        op["summary"] = summary
        op["description"] = description
        if (method, path) in OPEN_ROUTES:
            op["security"] = [{}]
        paths.setdefault(path, {})[method] = op

    schemas = full.get("components", {}).get("schemas", {})
    keep: set[str] = set()
    todo = _refs(paths)
    while todo:
        name = todo.pop()
        if name in keep or name not in schemas:
            continue
        keep.add(name)
        todo |= _refs(schemas[name])

    return {
        "openapi": full.get("openapi", "3.1.0"),
        "info": {
            "title": "Arcadarr API",
            "version": API_VERSION,
            "description": DESCRIPTION,
            "license": {"name": "GPL-3.0", "identifier": "GPL-3.0-only"},
        },
        "servers": [{"url": "http://localhost:6502", "description": "Your Arcadarr"}],
        "tags": TAGS,
        "security": [{"ApiKeyHeader": []}, {"ApiKeyQuery": []}, {"SessionCookie": []}],
        "paths": dict(sorted(paths.items())),
        "components": {
            "securitySchemes": SECURITY_SCHEMES,
            "schemas": {k: schemas[k] for k in sorted(keep)},
        },
    }


def render(spec: dict[str, Any]) -> str:
    return json.dumps(spec, indent=2, ensure_ascii=False) + "\n"


def current_text() -> str:
    from .main import app

    return render(build_spec(app.openapi()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true", help="fail if the file is out of date")
    args = ap.parse_args(argv)

    text = current_text()
    if args.check:
        have = args.out.read_text(encoding="utf-8") if args.out.exists() else ""
        if have != text:
            print(
                f"{args.out} is out of date. Run: python -m arcadarr.openapi_public",
                file=sys.stderr,
            )
            return 1
        print(f"{args.out} is up to date.")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {args.out} ({len(text):,} bytes).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
