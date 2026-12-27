"""Which address a request really came from, behind a reverse proxy or not.

A reverse proxy connects to Arcadarr itself and passes the visitor's
address on in ``X-Forwarded-For``. Anyone can send that header, so it is
only believed when the connection comes from an address listed in
``ARCADARR_TRUSTED_PROXIES``.

``TrustedProxyMiddleware`` does that rewrite (in place of uvicorn's own
proxy-header handling) and also keeps the real connecting address, so the
"not required for local addresses" sign-in opt-out can tell a home-network
visitor from an internet visitor that a Docker-network proxy passed on:
both arrive from a private address, but only the second carries a
forwarding header from a proxy we were never told to trust.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable

PEER_KEY = "arcadarr.peer"
PEER_TRUSTED_KEY = "arcadarr.peer_trusted"

# Headers a proxy uses to pass on the visitor's address.
_FORWARDING_HEADERS = (b"x-forwarded-for", b"forwarded", b"x-real-ip")


class TrustedHosts:
    """A list like ``"127.0.0.1, 172.18.0.0/16"``, or ``"*"`` for any."""

    def __init__(self, spec: str | Iterable[str] | None) -> None:
        if spec is None:
            spec = ""
        items = spec.split(",") if isinstance(spec, str) else list(spec)
        items = [i.strip() for i in items if i and i.strip()]
        self.any = "*" in items
        self._nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        self._names: set[str] = set()
        for item in items:
            if item == "*":
                continue
            try:
                self._nets.append(ipaddress.ip_network(item, strict=False))
            except ValueError:
                self._names.add(item)

    def __contains__(self, host: str | None) -> bool:
        if not host:
            return False
        if self.any:
            return True
        if host in self._names:
            return True
        try:
            ip = ipaddress.ip_address(host.split("%", 1)[0])
        except ValueError:
            return False
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return any(ip in net for net in self._nets)


def _header(scope, name: bytes) -> str | None:
    for key, value in scope.get("headers") or ():
        if key.lower() == name:
            return value.decode("latin-1")
    return None


def has_forwarding_header(scope) -> bool:
    names = {key.lower() for key, _ in scope.get("headers") or ()}
    return any(h in names for h in _FORWARDING_HEADERS)


class TrustedProxyMiddleware:
    """Record the connecting address, then believe X-Forwarded-For and
    X-Forwarded-Proto only when that address is a trusted proxy."""

    def __init__(self, app, trusted_hosts: str | Iterable[str] | None = None) -> None:
        self.app = app
        if trusted_hosts is None:
            from .config import settings

            trusted_hosts = settings.trusted_proxies
        self.trusted = TrustedHosts(trusted_hosts)

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            client = scope.get("client")
            peer = client[0] if client else None
            trusted = peer in self.trusted
            scope[PEER_KEY] = peer
            scope[PEER_TRUSTED_KEY] = trusted
            if trusted:
                proto = _header(scope, b"x-forwarded-proto")
                if proto:
                    proto = proto.split(",")[0].strip().lower()
                    if proto in ("http", "https", "ws", "wss"):
                        if scope["type"] == "websocket":
                            proto = {"http": "ws", "https": "wss"}.get(proto, proto)
                        else:
                            proto = {"ws": "http", "wss": "https"}.get(proto, proto)
                        scope["scheme"] = proto
                xff = _header(scope, b"x-forwarded-for")
                if xff:
                    host = self._visitor(xff)
                    if host:
                        scope["client"] = (host, 0)
        await self.app(scope, receive, send)

    def _visitor(self, xff: str) -> str | None:
        """The nearest address in the chain that isn't a trusted proxy."""
        hops = [h.strip() for h in xff.split(",") if h.strip()]
        if not hops:
            return None
        if self.trusted.any:
            return hops[0]
        for hop in reversed(hops):
            if hop not in self.trusted:
                return hop
        return hops[0]


def bypass_address(request) -> str | None:
    """The address the local-address opt-out may judge, or None when it
    can't be trusted.

    A request that carries a forwarding header came through a proxy. Its
    address is only believable when that proxy is listed in
    ARCADARR_TRUSTED_PROXIES (and the list isn't ``*``, which would let any
    visitor claim a home address). Otherwise the connecting address is the
    proxy's, which is often private, so the opt-out must not apply.
    """
    scope = request.scope
    client = request.client.host if request.client else None
    if not has_forwarding_header(scope):
        return client
    if PEER_TRUSTED_KEY not in scope:
        # Not behind TrustedProxyMiddleware: no way to know. Refuse.
        return None
    if not scope[PEER_TRUSTED_KEY]:
        return None
    from .config import settings

    if TrustedHosts(settings.trusted_proxies).any:
        return None
    if _header(scope, b"x-forwarded-for") is None:
        # A trusted proxy that sent only Forwarded / X-Real-IP: the
        # address we have is still the proxy's own.
        return None
    return client
