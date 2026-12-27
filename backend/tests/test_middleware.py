"""Rate limit + access log middleware tests."""

from __future__ import annotations

import logging

import pytest

from arcadarr.main import create_app
from arcadarr.middleware import RateLimitMiddleware


def _find_rate_limit_middleware(app):
    """Pull the configured RateLimitMiddleware instance out of the
    Starlette middleware stack so tests can adjust capacity / reset."""
    # Build the middleware chain so the actual instances exist.
    app.build_middleware_stack()
    cur = app.middleware_stack
    while cur is not None:
        if isinstance(cur, RateLimitMiddleware):
            return cur
        cur = getattr(cur, "app", None)
    return None


def test_rate_limit_blocks_after_capacity(client):
    """A small capacity makes the test fast — replace the bucket."""
    app = client.app
    middleware = _find_rate_limit_middleware(app)
    assert middleware is not None
    middleware.capacity = 3
    middleware.refill_rate = 0  # no refill during the burst
    middleware.reset()

    # First 3 requests succeed, 4th hits 429.
    for _ in range(3):
        assert client.get("/api/games").status_code == 200
    res = client.get("/api/games")
    assert res.status_code == 429
    assert res.headers["Retry-After"]
    assert res.headers["X-RateLimit-Limit"] == "3"
    assert res.headers["X-RateLimit-Remaining"] == "0"

    # Reset for follow-up tests.
    middleware.capacity = 60
    middleware.refill_rate = 1
    middleware.reset()


def test_rate_limit_exempts_health(client):
    app = client.app
    middleware = _find_rate_limit_middleware(app)
    middleware.capacity = 2
    middleware.refill_rate = 0
    middleware.reset()

    for _ in range(10):
        assert client.get("/api/system/health").status_code == 200

    middleware.capacity = 60
    middleware.refill_rate = 1
    middleware.reset()


def test_rate_limit_exempts_static_root(client):
    app = client.app
    middleware = _find_rate_limit_middleware(app)
    middleware.capacity = 1
    middleware.refill_rate = 0
    middleware.reset()
    # The static index isn't built into the test client, so / will 404,
    # but the middleware exemption is what we care about — it should NOT
    # 429 either.
    res1 = client.get("/")
    res2 = client.get("/")
    assert 429 not in (res1.status_code, res2.status_code)

    middleware.capacity = 60
    middleware.refill_rate = 1
    middleware.reset()


def test_access_log_emits_one_line_per_request(client, caplog):
    caplog.set_level(logging.INFO, logger="arcadarr.access")
    client.get("/api/games")
    matching = [r for r in caplog.records if r.name == "arcadarr.access"]
    assert matching
    msg = matching[-1].getMessage()
    assert "GET" in msg
    assert "/api/games" in msg
    assert "200" in msg
    assert "ms" in msg


def test_access_log_records_status(client, caplog):
    caplog.set_level(logging.INFO, logger="arcadarr.access")
    client.get("/api/games/9999")  # 404
    matching = [r for r in caplog.records if r.name == "arcadarr.access"]
    msg = matching[-1].getMessage()
    assert "404" in msg


def test_response_includes_rate_limit_headers(client):
    res = client.get("/api/games")
    assert "X-RateLimit-Limit" in res.headers
    assert "X-RateLimit-Remaining" in res.headers


def test_rate_limit_exempts_cover_images(client):
    """A page of game cards fetches many covers; they must not use up the bucket."""
    middleware = _find_rate_limit_middleware(client.app)
    middleware.capacity = 2
    middleware.refill_rate = 0
    middleware.reset()

    for _ in range(10):
        assert client.get("/api/games/1/cover").status_code != 429
    assert client.get("/api/games").status_code == 200

    middleware.capacity = 60
    middleware.refill_rate = 1
    middleware.reset()
