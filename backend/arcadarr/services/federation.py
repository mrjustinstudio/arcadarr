"""Federated indexer registry.

The Cardigann story is "drop a YAML file in ``ARCADARR_DATA_DIR/indexers/``
and it'll be picked up". The federation story is "browse a community
list of those YAML files and one-click install the ones you want".

The registry is a JSON document at a configurable URL. Format:

    {
        "version": 1,
        "indexers": [
            {
                "id": "myrareroms",
                "name": "MyRareROMs",
                "description": "USA NES + SNES retro torrents",
                "url": "https://myrareroms.example.com",
                "yaml_url": "https://raw.githubusercontent.com/.../myrareroms.yml",
                "checksum_sha256": "abc...",   // optional but recommended
                "categories": ["nes", "snes"],
                "maintainer": "https://github.com/whoever",
                "updated_at": "2026-01-15"
            },
            ...
        ]
    }

Pulling and parsing is best-effort: a missing or malformed registry
turns into an :class:`FederationError` with a human message; install
failures (network error, checksum mismatch) write nothing to disk.
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from dataclasses import dataclass

import httpx

from .. import outside_json, runtime_config
from ..config import settings
from ..words import tr
from . import reach

REGISTRY_URL_KEY = "federation.registry_url"
# No registry by default. ARCADARR_FEDERATION_REGISTRY_URL (config.py) sets
# one for an install; Settings > Indexers sets it per install.
DEFAULT_REGISTRY_URL = settings.federation_registry_url
LAST_FETCH_KEY = "federation.last_fetched_at"


class FederationError(RuntimeError):
    """Raised when the registry cannot be fetched, parsed, or installed
    from. The message is user-safe."""


class RegistrySetting(FederationError):
    """The registry address setting needs fixing: nothing was asked of a
    registry, so it isn't one that failed to answer."""


class NoRegistry(RegistrySetting):
    """No registry address is set."""


class BadRegistryAddress(ValueError):
    """The address given isn't one a request can be sent to."""


@dataclass
class RegistryEntry:
    id: str
    name: str
    description: str
    yaml_url: str
    url: str | None = None
    checksum_sha256: str | None = None
    categories: tuple[str, ...] = ()
    maintainer: str | None = None
    updated_at: str | None = None
    installed: bool = False

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "yaml_url": self.yaml_url,
            "url": self.url,
            "checksum_sha256": self.checksum_sha256,
            "categories": list(self.categories),
            "maintainer": self.maintainer,
            "updated_at": self.updated_at,
            "installed": self.installed,
        }


# ---------- Registry URL ----------


def get_registry_url() -> str:
    return str(
        runtime_config.get_with_fallback(REGISTRY_URL_KEY, DEFAULT_REGISTRY_URL),
    )


def set_registry_url(url: str) -> None:
    """Save the registry address; empty clears it. BadRegistryAddress, with
    words, for one a request can't be sent to."""
    url = (url or "").strip()
    if url:
        problem = reach.address_problem(url)
        if problem:
            raise BadRegistryAddress(problem)
    runtime_config.set_value(REGISTRY_URL_KEY, url)


# ---------- Fetch + parse ----------


def _http_get(url: str, *, timeout: float = 10.0) -> bytes:
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as h:
            res = h.get(url)
            res.raise_for_status()
            return res.content
    except reach.SEND_ERRORS as e:
        logging.getLogger(__name__).warning("Indexer registry %s: %s", url, e)
        raise FederationError(tr("Could not reach {url}: {why}", url=url, why=reach.why(e))) from e


def _parse_entries(blob: bytes) -> list[RegistryEntry]:
    try:
        data = outside_json.loads(blob.decode("utf-8"))
    except ValueError as e:  # bad UTF-8, bad JSON, or nested too deep
        logging.getLogger(__name__).warning("Indexer registry isn't readable: %s", e)
        raise FederationError(tr("Registry is not valid JSON")) from e
    if not isinstance(data, dict) or "indexers" not in data:
        raise FederationError(tr("Registry is missing top-level 'indexers' array."))

    entries: list[RegistryEntry] = []
    for raw in data.get("indexers", []):
        if not isinstance(raw, dict):
            continue
        try:
            entry = RegistryEntry(
                id=str(raw["id"]),
                name=str(raw.get("name") or raw["id"]),
                description=str(raw.get("description") or ""),
                yaml_url=str(raw["yaml_url"]),
                url=raw.get("url"),
                checksum_sha256=raw.get("checksum_sha256"),
                categories=tuple(raw.get("categories") or ()),
                maintainer=raw.get("maintainer"),
                updated_at=raw.get("updated_at"),
            )
        except KeyError:
            # Skip malformed rows quietly so one bad entry doesn't kill
            # the whole registry list.
            continue
        entries.append(entry)
    return entries


def fetch_registry(*, refresh: bool = False) -> list[RegistryEntry]:
    """Fetch and parse the registry. Returns the list with each
    entry's ``installed`` flag populated by checking the local
    indexers dir for a file named ``<id>.yml``."""
    url = get_registry_url().strip()
    if not url:
        raise NoRegistry(tr("No registry address set. Enter one in Settings > Indexers."))
    # One saved before addresses were checked, or set in the environment.
    problem = reach.address_problem(url)
    if problem:
        raise RegistrySetting(
            tr("The registry address needs fixing in Settings > Indexers: {why}", why=problem)
        )
    blob = _http_get(url)
    runtime_config.set_value(LAST_FETCH_KEY, int(time.time()))
    entries = _parse_entries(blob)

    indexers_dir = settings.indexers_dir
    indexers_dir.mkdir(parents=True, exist_ok=True)
    installed = {p.stem for p in indexers_dir.glob("*.yml")}
    installed |= {p.stem for p in indexers_dir.glob("*.yaml")}
    for e in entries:
        if e.id in installed:
            e.installed = True
    return entries


# ---------- Install / uninstall ----------


_SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9_\-.]{0,63}$", re.IGNORECASE)


def _safe_id(entry_id: str) -> str:
    if not _SAFE_ID.match(entry_id):
        raise FederationError(
            tr("Indexer id {entry_id} contains unsafe characters.", entry_id=repr(entry_id)),
        )
    return entry_id


def install(entry_id: str) -> dict:
    """Install ``entry_id`` from the current registry into the
    operator's local indexers directory. Returns a small status dict."""
    entry_id = _safe_id(entry_id)
    entries = {e.id: e for e in fetch_registry()}
    entry = entries.get(entry_id)
    if entry is None:
        raise FederationError(tr("Unknown indexer id {entry_id}.", entry_id=repr(entry_id)))

    yaml_blob = _http_get(entry.yaml_url)
    if entry.checksum_sha256:
        digest = hashlib.sha256(yaml_blob).hexdigest()
        if digest.lower() != entry.checksum_sha256.lower():
            raise FederationError(
                tr(
                    "Indexer YAML checksum does not match registry ({digest} vs {checksum_sha256}).",
                    digest=digest,
                    checksum_sha256=entry.checksum_sha256,
                ),
            )

    indexers_dir = settings.indexers_dir
    indexers_dir.mkdir(parents=True, exist_ok=True)
    target = indexers_dir / f"{entry.id}.yml"
    target.write_bytes(yaml_blob)

    # Reload Cardigann so the new definition is searchable immediately.
    from . import indexer_registry as registry

    registry.reload_cardigann()

    return {"id": entry.id, "installed": True, "bytes": len(yaml_blob)}


def uninstall(entry_id: str) -> dict:
    """Remove an installed federated indexer. Returns ``{removed: bool}``."""
    entry_id = _safe_id(entry_id)
    indexers_dir = settings.indexers_dir
    candidates = [
        indexers_dir / f"{entry_id}.yml",
        indexers_dir / f"{entry_id}.yaml",
    ]
    removed = False
    for c in candidates:
        if c.exists():
            c.unlink()
            removed = True

    from . import indexer_registry as registry

    registry.reload_cardigann()
    return {"id": entry_id, "removed": removed}
