"""HTTP middleware: request logging + per-IP rate limiting.

Both layers are pure-stdlib so we don't pull in another dependency
just for these features.

Request log line shape:
    INFO arcadarr.access GET /api/games 200 12ms 127.0.0.1

Rate limiter is a token bucket: 60 requests per minute per source IP
by default, refilled at one token per second. Health, metrics, and
the static frontend bundle are exempt — operators may scrape /metrics
once per second from Prometheus, and a fast-clicking UI session can
reasonably exceed 60/min on /api/* in burst.
"""

from __future__ import annotations

import logging
import re
import time
from collections import defaultdict
from threading import Lock

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from .words import tr

logger = logging.getLogger("arcadarr.access")


# ---------- request logger ----------


class AccessLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            ms = int((time.perf_counter() - started) * 1000)
            logger.exception(
                "%s %s 500 %dms %s",
                request.method,
                request.url.path,
                ms,
                _client_ip(request),
            )
            raise
        ms = int((time.perf_counter() - started) * 1000)
        logger.info(
            "%s %s %s %dms %s",
            request.method,
            request.url.path,
            response.status_code,
            ms,
            _client_ip(request),
        )
        return response


def _client_ip(request) -> str:
    # TrustedProxyMiddleware has already swapped in the visitor's address
    # when a trusted proxy sent X-Forwarded-For. Reading the header here
    # would let anyone pick their own address (and dodge the rate limit).
    if request.client and request.client.host:
        return request.client.host
    return "-"


# ---------- rate limiter ----------


_DEFAULT_CAPACITY = 60  # tokens
_DEFAULT_REFILL_RATE = 1  # tokens per second
_EXEMPT_PREFIXES = (
    "/assets/",
    "/static/",
)
# Game cover images: a page of game cards asks for dozens at once, and
# counting them would leave nothing in the bucket for the page's own calls.
# The RetroCouch TV app's game grid does the same (/api/couch/games/N/cover).
# So do the screenshots that games without a cover show.
_EXEMPT_GET = re.compile(r"^/api(?:(?:/couch)?/games/[0-9]+/cover|/games/[0-9]+/screenshot)$")
_EXEMPT_EXACT = {
    "/",
    "/favicon.svg",
    "/api/system/health",
    "/metrics",
}


class _Bucket:
    __slots__ = ("tokens", "last_refill")

    def __init__(self, tokens: float, last_refill: float):
        self.tokens = tokens
        self.last_refill = last_refill


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app: ASGIApp,
        *,
        capacity: int = _DEFAULT_CAPACITY,
        refill_rate: float = _DEFAULT_REFILL_RATE,
    ) -> None:
        super().__init__(app)
        self.capacity = capacity
        self.refill_rate = refill_rate
        self._buckets: dict[str, _Bucket] = defaultdict(lambda: _Bucket(capacity, time.monotonic()))
        self._lock = Lock()

    def _allow(self, ip: str) -> tuple[bool, int, float]:
        now = time.monotonic()
        with self._lock:
            bucket = self._buckets[ip]
            elapsed = max(0.0, now - bucket.last_refill)
            bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.refill_rate)
            bucket.last_refill = now
            if bucket.tokens >= 1:
                bucket.tokens -= 1
                return True, int(bucket.tokens), 0.0
            if self.refill_rate <= 0:
                retry_after = float("inf")
            else:
                retry_after = max(0.0, (1 - bucket.tokens) / self.refill_rate)
            return False, 0, retry_after

    async def dispatch(self, request, call_next):
        # Test / e2e escape hatch. The Playwright suite drives the SPA
        # at speeds well above the per-IP bucket; setting this env var
        # opts the whole middleware out without removing it from the
        # stack (so the wiring still gets exercised).
        import os as _os

        if _os.environ.get("ARCADARR_DISABLE_RATE_LIMIT") == "1":
            return await call_next(request)
        from . import url_base

        path = url_base.route_path(request)
        if path in _EXEMPT_EXACT or any(path.startswith(p) for p in _EXEMPT_PREFIXES):
            return await call_next(request)
        if request.method == "GET" and _EXEMPT_GET.match(path):
            return await call_next(request)
        ip = _client_ip(request)
        ok, remaining, retry_after = self._allow(ip)
        if not ok:
            retry_header = "60" if retry_after == float("inf") else str(int(retry_after) + 1)
            response = JSONResponse(
                {"detail": tr("Too many requests")},
                status_code=429,
                headers={
                    "Retry-After": retry_header,
                    "X-RateLimit-Limit": str(self.capacity),
                    "X-RateLimit-Remaining": "0",
                },
            )
            return response
        response = await call_next(request)
        # Headers can help operators understand why their script paused.
        response.headers.setdefault("X-RateLimit-Limit", str(self.capacity))
        response.headers.setdefault("X-RateLimit-Remaining", str(remaining))
        return response

    def reset(self) -> None:
        """Test helper — clear the bucket map."""
        with self._lock:
            self._buckets.clear()


# ---------- security headers ----------


# Tight CSP: same-origin only. The fonts ship in the frontend bundle
# (no Google Fonts), which is hashed, so a strict default-src 'self'
# is fine. No inline scripts or styles: React sets styles through the DOM,
# which a CSP allows, and the start-problem page sends its own CSP.
# Covers from the metadata sites come through Arcadarr (/api/covers), so
# pictures load only from here. The live updates' WebSocket is this same
# site (/ws/events), which 'self' covers in today's browsers, so connect-src
# names no other host (ws: and wss: alone would allow any: ZAP 10055).
_DEFAULT_CSP = (
    "default-src 'self'; "
    "img-src 'self' data: blob:; "
    "style-src 'self'; "
    "font-src 'self' data:; "
    "script-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "form-action 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'"
)

# Browser features no page here uses are off. Copying to the clipboard (the
# launch command, the calendar feed address) and full screen are only for
# this site. Only names browsers know: an unknown one is a console error.
PERMISSIONS_POLICY = ", ".join(
    [
        *(
            f"{name}=()"
            for name in (
                "accelerometer",
                "autoplay",
                "bluetooth",
                "camera",
                "display-capture",
                "encrypted-media",
                "geolocation",
                "gyroscope",
                "hid",
                "idle-detection",
                "magnetometer",
                "microphone",
                "midi",
                "payment",
                "picture-in-picture",
                "publickey-credentials-get",
                "screen-wake-lock",
                "serial",
                "usb",
                "xr-spatial-tracking",
            )
        ),
        "clipboard-write=(self)",
        "fullscreen=(self)",
    ]
)


class WebFilesGZip:
    """Compresses the web pages and their scripts and styles (the main script
    shrinks to about a third), for a browser that asks for it. API answers and
    the event socket are left alone, so a key or cookie is never compressed
    beside text a visitor chose; pictures are already compressed and
    Starlette skips them. From The Vault."""

    def __init__(self, app) -> None:
        from starlette.middleware.gzip import GZipMiddleware

        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1024)

    async def __call__(self, scope, receive, send) -> None:
        from starlette._utils import get_route_path

        path = get_route_path(scope) if scope["type"] == "http" else ""
        if scope["type"] == "http" and not path.startswith(("/api/", "/ws/")):
            await self.gzip(scope, receive, send)
        else:
            await self.app(scope, receive, send)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Applies a small set of safe-by-default security headers to every
    response. Operators can override individual values with environment
    config later if they need to host the UI inside an iframe / under a
    different CSP regime."""

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        # ``setdefault`` so endpoints that customised these (e.g. the
        # cover endpoint setting Content-Type) keep their values.
        response.headers.setdefault("Content-Security-Policy", _DEFAULT_CSP)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        # Everything comes from this server, so the page can be kept apart
        # from other sites' windows and refuse their files.
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Cross-Origin-Embedder-Policy", "require-corp")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        return response
