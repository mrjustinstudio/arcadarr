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
        path = request.url.path
        if path in _EXEMPT_EXACT or any(path.startswith(p) for p in _EXEMPT_PREFIXES):
            return await call_next(request)
        if request.method == "GET" and _EXEMPT_GET.match(path):
            return await call_next(request)
        ip = _client_ip(request)
        ok, remaining, retry_after = self._allow(ip)
        if not ok:
            retry_header = "60" if retry_after == float("inf") else str(int(retry_after) + 1)
            response = JSONResponse(
                {"detail": "Too many requests"},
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
# is fine.
_DEFAULT_CSP = (
    "default-src 'self'; "
    "img-src 'self' data: https:; "
    "style-src 'self' 'unsafe-inline'; "
    "font-src 'self' data:; "
    "script-src 'self'; "
    "connect-src 'self' ws: wss:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'"
)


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
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=()",
        )
        return response
