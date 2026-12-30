"""Import lists: outside sources of games to add to the library.

Like Radarr's import lists, each source turns into a list of entries
that the sync adds as new games. Syncs only ever add: nothing is
removed or changed when a game drops off a list.

A list class needs:

- ``name`` — a short id, also the settings prefix ``import_lists.<name>.*``
- ``label`` — what Settings shows
- ``SETTINGS_KEYS`` / ``SECRET_SETTINGS`` — its settings, for the allowlist
- ``from_config()`` — an instance, or None when it isn't set up
- ``fetch()`` — a list of entry dicts with at least ``platform_slug`` and
  ``title``; ``slug``, ``igdb_id``, ``thegamesdb_id``, ``mobygames_id``,
  ``screenscraper_id``, ``publisher``, ``developer`` and ``release_date``
  are used when present. Raises ``ImportListError`` with a readable
  message when the source can't be read.

Each module is self-contained so it can be copied to a sibling app.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

import httpx

from .. import outside_json
from ..words import tr

# Guard rails for what one list may hand us.
MAX_BYTES = 10 * 1024 * 1024
MAX_ENTRIES = 10_000

ENTRY_FIELDS = (
    "platform_slug",
    "slug",
    "title",
    "igdb_id",
    "thegamesdb_id",
    "mobygames_id",
    "screenscraper_id",
    "publisher",
    "developer",
    "release_date",
)
_INT_FIELDS = ("igdb_id", "thegamesdb_id", "mobygames_id", "screenscraper_id")


class ImportListError(Exception):
    """The list couldn't be read; the message is shown to the operator."""


class ImportList(Protocol):
    name: str
    label: str

    def fetch(self) -> list[dict[str, Any]]: ...


def get_json(client: httpx.Client, url: str, **kwargs) -> Any:
    """GET ``url`` and parse JSON, with friendly errors and a size cap."""
    try:
        with client.stream("GET", url, **kwargs) as r:
            if r.status_code in (401, 403):
                raise ImportListError(
                    tr(
                        "HTTP {status_code}: the list refused the request (check the API key)",
                        status_code=r.status_code,
                    )
                )
            if r.status_code >= 400:
                raise ImportListError(tr("HTTP {status_code} from {url}", status_code=r.status_code, url=url))
            chunks: list[bytes] = []
            size = 0
            for chunk in r.iter_bytes():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ImportListError(
                        tr("The list is larger than {value} MB", value=MAX_BYTES // (1024 * 1024))
                    )
                chunks.append(chunk)
    except httpx.HTTPError as e:
        from ..services import reach

        logging.getLogger(__name__).warning("Import list %s: %s", url, e)
        raise ImportListError(tr("Could not reach {url}: {why}", url=url, why=reach.why(e))) from e
    try:
        return outside_json.loads(b"".join(chunks))
    except ValueError as e:
        raise ImportListError(tr("The list isn't valid JSON")) from e


def normalise_entries(data: Any) -> list[dict[str, Any]]:
    """Accept ``{"games": [...]}`` (Arcadarr's export) or a bare array.

    Each item needs a title and a platform (``platform_slug``, or
    ``platform``). Unknown keys are dropped; ids that aren't numbers are
    ignored. Items without a title or platform are skipped."""
    if isinstance(data, dict):
        data = data.get("games")
    if not isinstance(data, list):
        raise ImportListError(tr('Expected a JSON array of games, or an object with a "games" array'))
    out: list[dict[str, Any]] = []
    for item in data[:MAX_ENTRIES]:
        if not isinstance(item, dict):
            continue
        platform = item.get("platform_slug") or item.get("platform")
        title = item.get("title")
        if not isinstance(platform, str) or not isinstance(title, str) or not title.strip():
            continue
        entry: dict[str, Any] = {"platform_slug": platform.strip().lower(), "title": title.strip()}
        for key in ENTRY_FIELDS:
            if key in entry or item.get(key) in (None, ""):
                continue
            value = item[key]
            if key in _INT_FIELDS:
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    continue
            elif not isinstance(value, str):
                continue
            entry[key] = value
        out.append(entry)
    return out
