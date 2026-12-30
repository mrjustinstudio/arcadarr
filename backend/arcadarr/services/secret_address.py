"""A saved key, token or password never follows a new address.

If someone changes only the address of a saved connection (Prowlarr, a
download client, an import list, an alert service, the backup webhook),
Arcadarr would send the saved secret to the new address, where whoever runs
it can read it. So Save and Test both refuse when a connection's address
(scheme, host, port, path or login name) differs from the saved one and its
saved secret wasn't typed again. An empty field or the "***" mask means "the
saved one" only for the same address.

A connection is a group of setting keys sharing a prefix (``indexers.prowlarr``,
``download_clients.qbittorrent``, ``notifications.smtp``...). Its addresses are
the keys ending in url, host, server, port or a login name; a group needs a
url, host or server to count, so a login name alone (ScreenScraper,
RetroAchievements: one fixed site) doesn't make the password go anywhere new.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlsplit

from .. import runtime_config

MASK = "***"
_PLACES = ("url", "urls", "host", "server")
_ALSO = ("port", "username", "user")
# Keys that share a prefix with unrelated secrets get their own group.
_OWN_GROUP = {
    "security.backup_webhook_url": "security.backup_webhook",
    "security.backup_webhook_auth_header": "security.backup_webhook",
}


@dataclass(frozen=True)
class Group:
    prefix: str
    secrets: frozenset[str]
    addresses: frozenset[str]


def _leaf_is(leaf: str, endings: tuple[str, ...]) -> bool:
    return any(leaf == e or leaf.endswith("_" + e) for e in endings)


def groups(writable: set[str] | frozenset[str], secret: set[str] | frozenset[str]) -> list[Group]:
    """Every connection with a saved secret and an address someone can type."""
    by_prefix: dict[str, set[str]] = defaultdict(set)
    for key in writable | secret:
        prefix = _OWN_GROUP.get(key) or key.rsplit(".", 1)[0]
        by_prefix[prefix].add(key)
    out = []
    for prefix, keys in sorted(by_prefix.items()):
        leaves = {k: k.rsplit(".", 1)[-1] for k in keys}
        places = {k for k, leaf in leaves.items() if _leaf_is(leaf, _PLACES)}
        if not places:
            continue
        addresses = places | {k for k, leaf in leaves.items() if _leaf_is(leaf, _ALSO) and k not in secret}
        secrets = frozenset(k for k in keys if k in secret)
        # A lone secret that is its own address (a Discord webhook URL) is
        # typed again whenever it changes, so it has nothing to guard.
        if secrets and (secrets != addresses or len(secrets) > 1):
            out.append(Group(prefix, secrets, frozenset(addresses)))
    return out


def same_address(old: str | None, new: str | None) -> bool:
    """Whether two values of an address field name the same place. URLs are
    compared by scheme, login name, host, port (default filled in) and path;
    anything else (a host, a port, a login name) as trimmed text, case
    ignored."""
    a, b = (old or "").strip(), (new or "").strip()
    if a == b:
        return True
    if "://" in a or "://" in b:
        try:
            pa, pb = urlsplit(a), urlsplit(b)
            return (
                pa.scheme.lower() == pb.scheme.lower()
                and pa.username == pb.username
                and (pa.hostname or "") == (pb.hostname or "")
                and _port(pa) == _port(pb)
                and pa.path.rstrip("/") == pb.path.rstrip("/")
            )
        except ValueError:
            return False
    return a.lower() == b.lower()


def _port(p) -> int | None:
    try:
        return p.port or {"http": 80, "https": 443, "ws": 80, "wss": 443}.get(p.scheme.lower())
    except ValueError:
        return None


def _typed(value) -> bool:
    """A secret typed in this save (not empty, not the page's mask)."""
    return isinstance(value, str) and bool(value.strip()) and value.strip() != MASK


def refused(values: dict, all_groups: list[Group]) -> list[str]:
    """The prefixes of the connections whose address changes in ``values``
    while a saved secret of theirs would be kept (left out, or the mask).
    Empty when the save or test may go ahead."""
    out = []
    for g in all_groups:
        changed = [
            k
            for k in g.addresses
            if k in values
            and values[k] not in (MASK, None, "")  # a cleared address goes nowhere
            and not same_address(_text(runtime_config.get_with_fallback(k)), _text(values[k]))
        ]
        if not changed:
            continue
        for s in sorted(g.secrets):
            if not runtime_config.get_with_fallback(s):
                continue
            # The secret comes again, or is cleared on purpose.
            if s in values and (_typed(values[s]) or values[s] in ("", None)):
                continue
            out.append(g.prefix)
            break
    return out


def _text(value) -> str | None:
    return None if value is None else str(value)


_NAMES = {
    "indexers.prowlarr": "Prowlarr",
    "download_clients.qbittorrent": "qBittorrent",
    "download_clients.sabnzbd": "SABnzbd",
    "download_clients.nzbget": "NZBGet",
    "download_clients.rtorrent": "rTorrent",
    "download_clients.download_station": "Download Station",
    "notifications.smtp": "Email",
    "security.backup_webhook": "Backup webhook",
    "import_lists.arcadarr": "Arcadarr import list",
    "import_lists.custom": "Custom import list",
}


def name(prefix: str) -> str:
    return _NAMES.get(prefix) or prefix.rsplit(".", 1)[-1].replace("_", " ").title()
