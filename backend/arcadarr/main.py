"""FastAPI app entrypoint.

The lifespan handler runs ``init_db`` on startup so the schema and any
new nullable columns are in place before the first request. Background
loops (queue_watcher, grab_sweep, discovery, rescan) will be wired in
later batches once the services they orchestrate exist.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import shutil
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from . import __version__, proxy, security, verification
from .api import (
    backups,
    blocklist,
    calendar,
    collections,
    couch,
    couch_link,
    couch_lobby,
    covers,
    discover,
    download_clients,
    extras,
    federation,
    franchises,
    games,
    history,
    import_files,
    indexers,
    library_folders,
    lists,
    logs,
    metadata,
    monitor_rules,
    notifications,
    platforms,
    processing,
    quality,
    queue,
    retroachievements,
    search,
    system,
    wanted,
    webhooks,
)
from .api import moving_over as moving_over_api
from .api import (
    security as security_api,
)
from .api import (
    settings as settings_api,
)
from .api import users as users_api
from .config import settings
from .db import SessionLocal, init_db
from .import_lists import import_lists_loop
from .middleware import AccessLogMiddleware, RateLimitMiddleware, SecurityHeadersMiddleware
from .proxy import TrustedProxyMiddleware
from .services import events as events_bus
from .services import library_dir, local_media, logbuffer, multi_disc, online_art
from .services.backup import backup_loop
from .services.dat_fetcher import dat_fetcher_loop
from .services.digest import digest_loop
from .services.discovery import discovery_loop
from .services.grab_sweep import grab_sweep_loop
from .services.health_checks import health_loop
from .services.indexer_registry import reload_cardigann
from .services.library_audit import library_audit_loop
from .services.queue_watcher import queue_watcher_loop
from .services.rescan import rescan_loop
from .services.seed import seed_platforms, seed_quality_profiles
from .services.update_check import update_check_loop
from .words import tr

ROUTERS = [
    games.router,
    covers.router,
    platforms.router,
    wanted.router,
    queue.router,
    blocklist.router,
    logs.router,
    history.router,
    calendar.router,
    indexers.router,
    download_clients.router,
    metadata.router,
    quality.router,
    settings_api.router,
    notifications.router,
    security_api.router,
    import_files.router,
    backups.router,
    system.router,
    search.router,
    discover.router,
    collections.router,
    franchises.router,
    monitor_rules.router,
    quality.presets_router,
    extras.router,
    processing.router,
    lists.router,
    library_folders.router,
    users_api.router,
    moving_over_api.router,
    retroachievements.router,
    webhooks.router,
    federation.router,
    couch_link.link_router,
    couch_link.admin_router,
    couch_lobby.router,
    couch_lobby.ws_router,
    couch.router,
]


class _CachedAssets(StaticFiles):
    """The built scripts and styles have their content's fingerprint in their
    names, so a browser may keep each one for a year: a new version has new
    names. From The Vault."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


LOW_DISK_THRESHOLD_BYTES = 1_073_741_824  # 1 GB


def _box_art_on_start() -> None:
    # Old scans made a game of every disc in a ".m3u" folder; fold those
    # first, so box art goes to the games that stay.
    multi_disc.refresh_safely()
    local_media.link_all_safely()
    online_art.start(auto=True)  # its own thread: a long first run never holds up a stop


@asynccontextmanager
async def lifespan(app: FastAPI):
    logbuffer.install(settings.data_dir)  # first, so startup messages reach the Logs page
    from . import migrations

    try:
        init_db()
    except migrations.StartupProblem as exc:
        # The server still starts, so the browser shows what happened
        # (startup_problem.py) instead of a connection error; nothing else
        # runs and the database isn't touched again.
        logging.getLogger("arcadarr").error("%s. %s", exc.title, exc)
        app.state.startup_problem = exc
        yield
        return
    if security.turn_sign_in_back_on_once():
        logging.getLogger("arcadarr").warning(
            "Sign-in was off and is now back on. To turn it off again: Settings > Security."
        )
    library_dir.apply_saved()
    # An upload from a move that didn't finish (Games > Import).
    from .services import moving_over

    moving_over.cleanup()
    seed_platforms()
    seed_quality_profiles()
    settings.dats_dir.mkdir(parents=True, exist_ok=True)
    verification.load_all_dats(settings.dats_dir)
    reload_cardigann()
    events_bus.bus.attach_loop(asyncio.get_running_loop())

    tasks = [
        asyncio.create_task(queue_watcher_loop(), name="queue_watcher"),
        asyncio.create_task(grab_sweep_loop(), name="grab_sweep"),
        asyncio.create_task(discovery_loop(), name="discovery"),
        asyncio.create_task(rescan_loop(), name="rescan"),
        asyncio.create_task(backup_loop(), name="backup"),
        asyncio.create_task(library_audit_loop(), name="library_audit"),
        asyncio.create_task(digest_loop(), name="digest"),
        asyncio.create_task(dat_fetcher_loop(), name="dat_fetcher"),
        asyncio.create_task(import_lists_loop(), name="import_lists"),
        asyncio.create_task(update_check_loop(), name="update_check"),
        asyncio.create_task(health_loop(), name="health"),
        # Once per start: box art for scanned games from ES-DE's media
        # folder, then from IGDB (if there's a key) for what ES-DE missed.
        asyncio.create_task(asyncio.to_thread(_box_art_on_start), name="box_art"),
        # Pictures added to the media folder later.
        asyncio.create_task(local_media.watch(), name="local_media"),
    ]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        # Drain cancellations so we don't leak warnings on shutdown.
        for t in tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass


# The built web app. A module setting so tests can point it at a stand-in.
STATIC_DIR = Path(__file__).parent / "static"


# FastAPI's own API pages. They describe the whole API, so they sit behind
# sign-in like the API itself.
API_DOC_PATHS = ("/docs", "/redoc", "/openapi.json")


def _is_page(path: str) -> bool:
    """A browser page (served by the web app's shell), not the API."""
    if path in API_DOC_PATHS or path.startswith("/docs/"):
        return False
    return not (path == "/api" or path.startswith("/api/") or path.startswith("/ws/") or path == "/metrics")


def _cross_site_write(request) -> bool:
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return False
    site = (request.headers.get("sec-fetch-site") or "").lower()
    if site in ("", "same-origin", "none"):
        return False
    return not request.headers.get("x-requested-with")


# No request body is read past this, signed in or not: without a limit,
# anyone who can reach Arcadarr could send one of any size, before signing
# in, and it would be kept in memory. Bigger ones get 413. Everything but
# the uploads and a few whole-list routes is a few KB; those set their own
# limit on the route, just above the route's own check so its own words
# answer first (backups, extras, games, moving_over, system, couch,
# collections, import_files, lists).
MAX_BODY = 1024 * 1024


def _mark_the_api_description(app: FastAPI, open_exact: set[str], open_prefixes: tuple[str, ...]) -> None:
    """/openapi.json says who may call each route, from the same rules the
    sign-in middleware and users.allowed() use: ``security`` on every route
    that needs sign-in, and ``x-admin-only`` on every one a User may not call.
    The quality checks ask each route as signed out and as a User and compare
    (.github/scripts/route_guard_check.py)."""
    import re

    from . import openapi_public
    from . import users as users_module

    plain = app.openapi

    def marked() -> dict:
        if app.openapi_schema is not None:
            return app.openapi_schema
        spec = plain()
        # The same schemes, by the same names, as docs/openapi.json.
        spec.setdefault("components", {})["securitySchemes"] = dict(openapi_public.SECURITY_SCHEMES)
        for path, item in spec.get("paths", {}).items():
            sample = re.sub(r"\{[^}]+\}", "1", path)
            if sample in open_exact or sample.startswith(open_prefixes):
                continue
            for method, op in item.items():
                if method not in ("get", "post", "put", "patch", "delete"):
                    continue
                op["security"] = [{"ApiKeyHeader": []}, {"ApiKeyQuery": []}, {"SessionCookie": []}]
                if not users_module.allowed(users_module.USER, method.upper(), sample):
                    op["x-admin-only"] = True
        app.openapi_schema = spec
        return spec

    app.openapi = marked


def create_app() -> FastAPI:
    from . import url_base as url_base_module

    app = FastAPI(
        title="Arcadarr",
        version=__version__,
        lifespan=lifespan,
        max_body_size=MAX_BODY,
    )

    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import JSONResponse

    from . import security as security_module

    # Paths that stay open even when auth_required is true. The login
    # endpoint and the public status endpoint must be reachable so the
    # operator can recover. /api/system/health is whitelisted so
    # external monitors don't need credentials.
    AUTH_OPEN_PREFIXES = ("/assets/", "/icons/")
    AUTH_OPEN_EXACT = {
        "/",
        "/favicon.svg",
        "/manifest.webmanifest",
        "/sw.js",
        "/api/security/login",
        "/api/security/logout",
        "/api/security/status",
        "/api/system/health",
        # A TV asking for a link code, and polling for its key.
        "/api/couch/link/start",
        "/api/couch/link/poll",
    }
    app.state.open_paths = frozenset(AUTH_OPEN_EXACT)  # tests/test_users.py

    from .services import couch_devices

    # Open while there's no admin account yet: what the first-run screen
    # needs to create one.
    SETUP_OPEN_EXACT = {"/api/security/password"}

    from . import users as users_module

    async def _scrubbed(response):
        """A User's JSON answer with paths, addresses and download links
        taken out (users.scrub)."""
        if "application/json" not in (response.headers.get("content-type") or ""):
            return response
        body = b"".join([chunk async for chunk in response.body_iterator])
        try:
            data = json.loads(body)
        except ValueError:
            return Response(body, status_code=response.status_code, media_type=response.media_type)
        headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length",)}
        return JSONResponse(users_module.scrub(data), status_code=response.status_code, headers=headers)

    async def _as(request, call_next, who):
        """Run the request as ``who``: refused when the role may not, and a
        User's answers carry no paths."""
        path = url_base_module.route_path(request)
        if request.method in ("GET", "HEAD") and _is_page(path):
            # The web app's own pages: the app shows a User what's theirs
            # (AdminOnly says when a page is for admins). The API decides.
            request.state.who = who
            return await call_next(request)
        if not users_module.allowed(who.role, request.method, path):
            return JSONResponse({"detail": tr("Only admins can do that."), "role": who.role}, status_code=403)
        request.state.who = who
        response = await call_next(request)
        if not who.is_admin:
            return await _scrubbed(response)
        return response

    class AuthMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            path = url_base_module.route_path(request)
            if not security_module.is_auth_required():
                return await call_next(request)
            if path in AUTH_OPEN_EXACT or any(path.startswith(p) for p in AUTH_OPEN_PREFIXES):
                # Open, but a signed-in person's role still counts (a User's
                # health answer and status carry no paths).
                who = security_module.session_who(request.cookies.get(security_module.SESSION_COOKIE))
                if who is not None and not who.is_admin:
                    request.state.who = who
                    return await _scrubbed(await call_next(request))
                return await call_next(request)
            if path in SETUP_OPEN_EXACT and security_module.awaiting_password():
                # First run, or an admin's sign-in was reset (reset-auth):
                # the sign-in page sets that password.
                return await call_next(request)
            if security_module.needs_setup() and not security_module.anyone_can_sign_in():
                # First run: nothing works until the admin account exists.
                if request.method in ("GET", "HEAD") and _is_page(path):
                    return await call_next(request)
                return JSONResponse(
                    {"detail": tr("Create the admin account first."), "setup_required": True},
                    status_code=401,
                )
            # WebSocket connections are routed through the asgi protocol
            # branch and never reach BaseHTTPMiddleware; the /ws/events
            # handler does its own auth check.
            cookie = request.cookies.get(security_module.SESSION_COOKIE)
            api_key = request.headers.get("x-api-key") or request.query_params.get("api_key")
            who = security_module.request_who(
                cookie=cookie, api_key=api_key, host=proxy.bypass_address(request)
            )
            if who is not None:
                return await _as(request, call_next, who)
            identity = None
            if path.startswith("/api/couch/") and couch_devices.device_for(request):
                # A linked TV's key: good on the couch API only. Its routes
                # check again; the admin ones refuse a TV's key.
                identity = "couch_device"
            if identity is None:
                # A signed-out browser opening a page (say /games) gets the
                # web app, which shows sign-in and comes back to the page.
                # Page paths only ever serve the app's shell, never data.
                if request.method in ("GET", "HEAD") and _is_page(path):
                    return await call_next(request)
                return JSONResponse(
                    {"detail": tr("Authentication required")},
                    status_code=401,
                    headers={"WWW-Authenticate": "X-Api-Key"},
                )
            return await call_next(request)

    app.add_middleware(AuthMiddleware)
    app.add_middleware(RateLimitMiddleware)

    class CrossSiteMiddleware(BaseHTTPMiddleware):
        """A change a browser says came from another site, or another app
        on the same NAS (same-site), is refused unless it carries
        X-Requested-With, which Arcadarr's pages send and another site
        can't add (it would need CORS, which Arcadarr never allows). Apps
        and scripts (RetroCouch, API keys) send no Sec-Fetch-Site, so they
        aren't affected. Covers signed-in browsers and the "no sign-in on
        local addresses" option alike."""

        async def dispatch(self, request, call_next):
            if _cross_site_write(request):
                return JSONResponse(
                    {"detail": tr("That change came from another site, so Arcadarr refused it.")},
                    status_code=403,
                )
            return await call_next(request)

    app.add_middleware(CrossSiteMiddleware)
    # Replies come in the language the page asked for (Accept-Language).
    from .words import RequestLanguage

    app.add_middleware(RequestLanguage)
    from .middleware import WebFilesGZip

    app.add_middleware(WebFilesGZip)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(AccessLogMiddleware)
    # Outermost: decides which address each request came from before
    # anything else looks (believes X-Forwarded-For only from
    # ARCADARR_TRUSTED_PROXIES).
    app.add_middleware(TrustedProxyMiddleware)
    # Outside that: when the database couldn't be opened, every request
    # gets the problem page (or a 503 for the API) and nothing reads the
    # database, sign-in included.
    from .startup_problem import StartupProblemMiddleware

    app.add_middleware(StartupProblemMiddleware)

    for router in ROUTERS:
        app.include_router(router)

    @app.get("/api/system/health")
    async def health(request: Request) -> dict:
        # Open so monitors and RetroCouch TVs can reach it without a key,
        # but only the overall result is public. Paths, free space and the
        # per-check detail need sign-in, the API key, or open mode.
        payload = _health_payload()
        if _health_caller_signed_in(request):
            return payload
        return {k: payload[k] for k in PUBLIC_HEALTH_FIELDS}

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics() -> str:
        return _render_metrics()

    @app.websocket("/ws/events")
    async def ws_events(websocket: WebSocket) -> None:
        if security_module.is_auth_required():
            cookie = websocket.cookies.get(security_module.SESSION_COOKIE)
            api_key = websocket.headers.get("x-api-key") or websocket.query_params.get("api_key")
            who = security_module.request_who(
                cookie=cookie, api_key=api_key, host=proxy.bypass_address(websocket)
            )
            # Live events are for admins (they can name files and folders).
            if who is None or not who.is_admin:
                # 1008 = policy violation, the closest match for an auth refusal
                await websocket.close(code=1008)
                return
        await websocket.accept()
        try:
            async for evt in events_bus.bus.subscribe():
                await websocket.send_json(events_bus.event_to_dict(evt))
        except WebSocketDisconnect:
            return

    static_dir = STATIC_DIR
    if static_dir.exists():
        assets_dir = static_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", _CachedAssets(directory=assets_dir), name="assets")
        # The light and dark icons (favicon, home screen, manifest).
        icons_dir = static_dir / "icons"
        if icons_dir.exists():
            app.mount("/icons", StaticFiles(directory=icons_dir), name="icons")

        def _index() -> HTMLResponse:
            return HTMLResponse(
                url_base_module.render_index(static_dir / "index.html", url_base_module.ACTIVE),
                headers={"Cache-Control": "no-cache"},
            )

        @app.get("/", include_in_schema=False)
        async def index() -> HTMLResponse:
            return _index()

        # PWA: manifest + service worker live at the root so the SW can
        # claim the whole origin scope. /favicon.svg is already served
        # from /assets via Vite's bundle, but the root request below
        # avoids a 404 when a freshly-installed PWA asks for it.
        @app.get("/manifest.webmanifest", include_in_schema=False)
        async def manifest() -> FileResponse:
            path = static_dir / "manifest.webmanifest"
            return Response(
                url_base_module.render_manifest(path, url_base_module.ACTIVE),
                media_type="application/manifest+json",
            )

        @app.get("/sw.js", include_in_schema=False)
        async def service_worker() -> FileResponse:
            return FileResponse(
                static_dir / "sw.js",
                media_type="application/javascript",
                headers={"Service-Worker-Allowed": f"{url_base_module.ACTIVE}/"},
            )

        @app.get("/favicon.svg", include_in_schema=False)
        async def favicon() -> FileResponse:
            return FileResponse(static_dir / "favicon.svg", media_type="image/svg+xml")

        # SPA fallback — when no other route matches a GET request and
        # the path doesn't look like /api, /ws, or /metrics, serve the
        # SPA shell so React Router can take over (/setup, /games,
        # /collections, etc.).
        #
        # We do this in a 404 exception handler rather than a wildcard
        # route, so:
        #   - POSTs to non-existent paths still 404 cleanly (not 405).
        #   - The router order isn't perturbed.
        #   - Anything that looks like an API path keeps its 404 JSON.
        from starlette.exceptions import HTTPException as _StarletteHTTPException
        from starlette.responses import JSONResponse as _JSONResponse

        @app.exception_handler(_StarletteHTTPException)
        async def _spa_or_404(request, exc):
            if exc.status_code == 404 and request.method == "GET":
                path = url_base_module.route_path(request)
                if not (
                    path.startswith("/api/")
                    or path.startswith("/ws/")
                    or path == "/metrics"
                    or path.startswith("/assets/")
                    or path.startswith("/icons/")
                ):
                    return _index()
            return _JSONResponse(
                {"detail": exc.detail},
                status_code=exc.status_code,
                headers=getattr(exc, "headers", None),
            )

    # A whole number past what SQLite holds (2**63 - 1) in an id, a query
    # value or a body field can never match a row or be saved: it is the
    # caller's mistake, so a 422, never a 500. One handler covers every route,
    # the ones added later included. A write that got that far rolls back with
    # its session.
    from starlette.responses import JSONResponse as _TooBigResponse

    @app.exception_handler(OverflowError)
    async def _too_big(request, exc):
        return _TooBigResponse(
            {"detail": tr("A number is too big. Whole numbers go up to {max}.", max=f"{2**63 - 1}")},
            status_code=422,
        )

    # The driver's own refusals of a value, on Postgres (SQLite takes them all;
    # these never reach it):
    # - a whole number past what the column holds (22003): the 422 SQLite
    #   gives a number past 2**63 - 1 (_too_big), since 64-bit columns
    #   (models.WHOLE_NUMBER) leave only those, apart from a database made
    #   before them;
    # - text with a NUL in it, which Postgres can't hold: a 400 in words;
    # - text longer than its column (22001): a 422 in words.
    # Anything else stays a 500 (or a 503 when busy, db.is_busy).
    from sqlalchemy.exc import DataError as _Refused

    @app.exception_handler(_Refused)
    async def _refused(request, exc):
        orig = exc.orig if exc.orig is not None else exc
        state = getattr(orig, "sqlstate", None) or ""
        if state == "22003":
            return await _too_big(request, exc)
        if "cannot contain NUL" in str(orig):
            return _TooBigResponse({"detail": tr("Text can't contain a NUL character.")}, status_code=400)
        if state == "22001":
            return _TooBigResponse({"detail": tr("Some of that text is too long to save.")}, status_code=422)
        return await _db_busy(request, exc)

    # A typed path with a NUL in it (typed_path.py), wherever it's met: a 400
    # in its own words, not the 500 Linux's ValueError was.
    from .typed_path import NotAPath

    @app.exception_handler(NotAPath)
    async def _not_a_path(request, exc):
        return _TooBigResponse({"detail": str(exc)}, status_code=400)

    # The database made a request wait too long, or let go of it: another
    # write held a lock past db.LOCK_WAIT_SECONDS, a Postgres deadlock or time
    # limit, a lost connection, or no free connection (db.is_busy). Busy, not
    # broken, so a 503 that says to try again; any other database error stays
    # a 500 and is logged as one.
    from sqlalchemy.exc import DBAPIError as _DbError
    from sqlalchemy.exc import TimeoutError as _PoolFull

    from .db import error_words, is_busy

    async def _db_busy(request, exc):
        if not is_busy(exc):
            raise exc
        logging.getLogger("arcadarr").warning(
            "%s %s: the database was busy or briefly gone: %s",
            request.method,
            request.url.path,
            error_words(exc),
        )
        return _TooBigResponse(
            {"detail": tr("Arcadarr is busy saving something else. Try again in a moment.")},
            status_code=503,
            headers={"Retry-After": "5"},
        )

    app.add_exception_handler(_DbError, _db_busy)
    app.add_exception_handler(_PoolFull, _db_busy)

    # Two writes of the same new row at the same moment, where a route doesn't
    # handle it itself: a 409 in words, and still an error in the log so it
    # gets fixed where it happened (upsert.py).
    from sqlalchemy.exc import IntegrityError as _Clash

    @app.exception_handler(_Clash)
    async def _clash(request, exc):
        logging.getLogger("arcadarr").error(
            # The traceback is redacted on its way to the log (logbuffer.redact).
            "%s %s: two writes clashed: %s",
            request.method,
            request.url.path,
            error_words(exc),
            exc_info=exc,
        )
        return _TooBigResponse(
            {"detail": tr("This was changed at the same moment. Try again.")}, status_code=409
        )

    # FastAPI's own 422 repeats the input it turned down, which couldn't always
    # be written (a 500): see _plain_errors.
    from fastapi.exceptions import RequestValidationError

    @app.exception_handler(RequestValidationError)
    async def _odd_input(request, exc):
        return _TooBigResponse({"detail": _plain_errors(exc.errors())}, status_code=422)

    _mark_the_api_description(app, AUTH_OPEN_EXACT, AUTH_OPEN_PREFIXES)

    # Outermost, so every route above works under the URL base.
    url_base_module.ACTIVE = url_base_module.resolve()
    if url_base_module.ACTIVE:
        app.add_middleware(url_base_module.UrlBaseMiddleware, base=url_base_module.ACTIVE)
    return app


# At most this many in one 422: a list of a million wrong items is one mistake.
MAX_ERRORS = 50


def _plain_errors(errors) -> list[dict]:
    """Each error's loc, msg and type, and nothing else (after Requestarr's).

    FastAPI's own 422 also repeats the input it turned down, and its ctx.
    That couldn't always be written, so it was a 500 on every route that
    takes a body: bytes that aren't text (sent as anything but JSON), NaN,
    Infinity and 1e999 (JSON has neither), and input nested deep enough that
    writing it passes Python's recursion limit. It also sent typed passwords
    back. No page or other app reads input or ctx, and the API description
    has both as optional."""
    plain = []
    for error in errors[:MAX_ERRORS]:
        loc = [
            part if isinstance(part, int | str) and not isinstance(part, bool) else str(part)
            for part in error.get("loc", ())
        ]
        plain.append({"type": str(error.get("type", "")), "loc": loc, "msg": str(error.get("msg", ""))})
    return plain


# What the open health endpoint shows a caller who isn't signed in: the
# overall result and version, plus what a RetroCouch TV scanning the network
# needs to recognise this server.
# "database" is what the Docker HEALTHCHECK reads: only Arcadarr itself and
# its own database, never a library folder, the disk or another app.
# "instance" tells a TV that two addresses (a NAS on two networks) are one
# server: the same random value from each.
PUBLIC_HEALTH_FIELDS = ("status", "version", "app", "couch", "server_name", "instance", "database")

# Made once each time the server starts, kept in memory only: nothing from the
# machine, a key or an address, so it says nothing but "the same running
# server". One process serves the app (uvicorn.Server, no workers), so every
# answer has the same one.
INSTANCE = secrets.token_hex(8)


def _health_caller_signed_in(request: Request) -> bool:
    if not security.is_auth_required():
        return True
    # Admins only: a User gets the public part, like a monitor (the detail
    # names paths and free space).
    cookie = request.cookies.get(security.SESSION_COOKIE)
    api_key = request.headers.get("x-api-key") or request.query_params.get("api_key")
    who = security.request_who(cookie=cookie, api_key=api_key, host=proxy.bypass_address(request))
    return who is not None and who.is_admin


def _health_payload() -> dict:
    db_ok = False
    db_error: str | None = None
    try:
        with SessionLocal() as s:
            s.execute(text("SELECT 1"))
            # Real write check via the Setting table.
            from . import runtime_config

            runtime_config.set_value("_health_ping", "1")
            db_ok = True
    except Exception:  # pragma: no cover — exercised in degraded-state tests
        # The exception's own text can hold SQL and file paths: it goes to
        # the log, and the answer says only what failed.
        logging.getLogger("arcadarr").exception("Health check: the database couldn't be written to")
        db_error = "The database couldn't be written to. The log has the details."

    target = settings.library_dir or settings.data_dir
    disk_ok = True
    free_bytes = 0
    low_space = False
    try:
        usage = shutil.disk_usage(target)
        free_bytes = usage.free
        low_space = free_bytes < LOW_DISK_THRESHOLD_BYTES
    except Exception:
        disk_ok = False

    lib = library_dir.health()
    lib_ok = lib["ok"]

    from .api.couch_link import server_name

    try:
        name = server_name()
    except Exception:  # pragma: no cover - the db check above reports it
        name = "Arcadarr"

    return {
        "status": "ok" if (db_ok and disk_ok and lib_ok) else "degraded",
        "database": "ok" if db_ok else "failing",
        # How a RetroCouch TV scanning the network knows this is Arcadarr
        # with the couch API, and what to call it.
        "app": "arcadarr",
        "couch": True,
        "server_name": name,
        "instance": INSTANCE,
        "version": __version__,
        "checks": {
            "db_write": {"ok": db_ok, "error": db_error},
            # Counts against "status" only when Arcadarr needs to write
            # there: no library folder, or a read-only in-place library, is ok.
            "library": {
                "ok": lib_ok,
                "path": lib["path"],
                "exists": lib["exists"],
                "writable": lib["writable"],
                "source": lib["source"],
                "organize": lib["organize"],
                "read_only": lib.get("read_only", False),
                "message": lib["message"],
            },
            "disk_space": {
                "ok": disk_ok,
                "free_bytes": free_bytes,
                "low_space": low_space,
                "threshold_bytes": LOW_DISK_THRESHOLD_BYTES,
                "path": str(target),
            },
        },
    }


def _render_metrics() -> str:
    """Render the Prometheus exposition. Plain string concatenation — keeping
    a hard dep-free metrics surface here is a long-standing *arr convention."""
    from .models import (  # local import — avoid circulars at module load
        Edition,
        Game,
        Grab,
        Platform,
        VerificationStatus,
    )

    lines: list[str] = []

    with SessionLocal() as s:
        rows = s.execute(
            text(
                "SELECT p.slug, g.status, COUNT(*) "
                "FROM game g JOIN platform p ON g.platform_id = p.id "
                "GROUP BY p.slug, g.status"
            )
        ).all()
        lines.append("# HELP arcadarr_games_total Games by platform and status.")
        lines.append("# TYPE arcadarr_games_total gauge")
        if not rows:
            lines.append("arcadarr_games_total 0")
        for slug, status, count in rows:
            lines.append(f'arcadarr_games_total{{platform="{slug}",status="{status}"}} {count}')

        rows = s.execute(
            text("SELECT verification_status, COUNT(*) FROM edition GROUP BY verification_status")
        ).all()
        lines.append("# HELP arcadarr_editions_total Editions by verification status.")
        lines.append("# TYPE arcadarr_editions_total gauge")
        if not rows:
            lines.append("arcadarr_editions_total 0")
        for vs, count in rows:
            lines.append(f'arcadarr_editions_total{{verification_status="{vs}"}} {count}')

        size = s.execute(text("SELECT COALESCE(SUM(file_size), 0) FROM edition")).scalar() or 0
        lines.append("# HELP arcadarr_library_size_bytes Total library size on disk.")
        lines.append("# TYPE arcadarr_library_size_bytes gauge")
        lines.append(f"arcadarr_library_size_bytes {size}")

        rows = s.execute(text("SELECT status, COUNT(*) FROM grab GROUP BY status")).all()
        lines.append("# HELP arcadarr_grabs_total Grabs by status.")
        lines.append("# TYPE arcadarr_grabs_total gauge")
        if not rows:
            lines.append("arcadarr_grabs_total 0")
        for status, count in rows:
            lines.append(f'arcadarr_grabs_total{{status="{status}"}} {count}')

        verified = (
            s.execute(
                text("SELECT COUNT(*) FROM edition WHERE verification_status IN (:n, :r)"),
                {
                    "n": VerificationStatus.VERIFIED_NOINTRO.value,
                    "r": VerificationStatus.VERIFIED_REDUMP.value,
                },
            ).scalar()
            or 0
        )
        total = s.execute(text("SELECT COUNT(*) FROM edition")).scalar() or 0
        pct = (verified / total) if total else 0.0
        lines.append("# HELP arcadarr_verified_pct Fraction of editions verified.")
        lines.append("# TYPE arcadarr_verified_pct gauge")
        lines.append(f"arcadarr_verified_pct {pct}")

    lines.append("# HELP arcadarr_ws_subscribers Active /ws/events subscribers.")
    lines.append("# TYPE arcadarr_ws_subscribers gauge")
    lines.append(f"arcadarr_ws_subscribers {events_bus.bus.subscriber_count}")

    # Touch the imports so static analyzers don't flag them — they're
    # there to make the dependency on ORM models explicit and to keep
    # the metrics in lockstep with the schema.
    _ = (Game, Platform, Edition, Grab)

    return "\n".join(lines) + "\n"


app = create_app()


# How long a stop waits for open requests and sockets before closing them.
SHUTDOWN_GRACE_SECONDS = 10


def _serve() -> None:
    from .services import lifecycle

    config = uvicorn.Config(
        "arcadarr.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        # TrustedProxyMiddleware (inside the app) handles X-Forwarded-*,
        # so uvicorn must not rewrite the address first.
        proxy_headers=False,
        # Open pages keep a live-updates socket open; without a limit a
        # restart would wait for every browser tab to close.
        timeout_graceful_shutdown=SHUTDOWN_GRACE_SECONDS,
    )
    server = uvicorn.Server(config)
    # Restart and Shut down in the web app stop this server gracefully.
    lifecycle.server = server
    server.run()
    lifecycle.after_server_stopped()


def _reset_auth(name: str | None = None) -> None:
    """Forgotten-password recovery: clear one admin's password (``--name``,
    or the first admin), the main API key and the local-address opt-out.
    Everyone else keeps their password. Sign-in stays required, so the next
    visit lets that admin set a new password."""
    from . import security as _security
    from .db import init_db
    from .users import UserError

    # The reset_auth_state helper writes to the database, so it has to
    # exist. init_db is idempotent.
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    try:
        who = _security.reset_auth_state(name)
    except UserError as e:
        print(str(e))
        raise SystemExit(1) from e
    if who:
        print(f"Sign-in reset for the admin “{who}”: open Arcadarr and set a new password for them.")
        print("Everyone else keeps their password. The main API key and the local-address")
        print("setting are cleared too; named API keys are kept.")
    else:
        print("Sign-in reset: there's no account yet. Open Arcadarr and create the admin account.")
    print(f"Data dir: {settings.data_dir}")
    from . import config as _config

    if _config.data_dir_source == "legacy":
        print(
            f"Notice: using ./data in the folder Arcadarr started from ({settings.data_dir.resolve()}). "
            f"New installs keep their data in {_config.user_data_dir()}; to keep using this folder "
            "from anywhere, set ARCADARR_DATA_DIR to it."
        )


def run(argv: list[str] | None = None) -> None:
    """``arcadarr`` CLI entry point.

    Subcommands beyond ``serve`` and ``reset-auth`` live in
    ``arcadarr.cli``. ``serve`` is the default when no subcommand is
    given so ``arcadarr`` (alone) still starts the server.
    """
    from . import cli

    parser = cli.build_parser()
    args = parser.parse_args(argv)
    cmd = args.cmd or "serve"

    if cmd == "reset-auth":
        _reset_auth(getattr(args, "name", None))
        return
    if cmd == "serve":
        _serve()
        return
    if cmd in cli.COMMANDS:
        rc = cli.COMMANDS[cmd](args)
        if rc:
            raise SystemExit(rc)
        return
    parser.print_help()
    raise SystemExit(2)


if __name__ == "__main__":
    run()
