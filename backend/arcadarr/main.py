"""FastAPI app entrypoint.

The lifespan handler runs ``init_db`` on startup so the schema and any
new nullable columns are in place before the first request. Background
loops (queue_watcher, grab_sweep, discovery, rescan) will be wired in
later batches once the services they orchestrate exist.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from . import __version__, proxy, security, verification
from .api import (
    blocklist,
    calendar,
    collections,
    couch,
    couch_link,
    couch_lobby,
    discover,
    download_clients,
    extras,
    federation,
    franchises,
    games,
    history,
    import_files,
    indexers,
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
from .api import (
    security as security_api,
)
from .api import (
    settings as settings_api,
)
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
from .services.indexer_registry import reload_cardigann
from .services.library_audit import library_audit_loop
from .services.queue_watcher import queue_watcher_loop
from .services.rescan import rescan_loop
from .services.seed import seed_platforms, seed_quality_profiles

ROUTERS = [
    games.router,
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
    retroachievements.router,
    webhooks.router,
    federation.router,
    couch_link.link_router,
    couch_link.admin_router,
    couch_lobby.router,
    couch_lobby.ws_router,
    couch.router,
]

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
    init_db()
    if security.turn_sign_in_back_on_once():
        logging.getLogger("arcadarr").warning(
            "Sign-in was off and is now back on. To turn it off again: Settings > Security."
        )
    library_dir.apply_saved()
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
# answer first (extras, games, system, couch, collections, import_files,
# lists).
MAX_BODY = 1024 * 1024


def create_app() -> FastAPI:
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
    AUTH_OPEN_PREFIXES = ("/assets/",)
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

    from .services import couch_devices

    # Open while there's no admin account yet: what the first-run screen
    # needs to create one.
    SETUP_OPEN_EXACT = {"/api/security/password"}

    class AuthMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            path = request.url.path
            if not security_module.is_auth_required():
                return await call_next(request)
            if path in AUTH_OPEN_EXACT or any(path.startswith(p) for p in AUTH_OPEN_PREFIXES):
                return await call_next(request)
            if security_module.needs_setup():
                # First run: nothing works until the admin account exists.
                if path in SETUP_OPEN_EXACT:
                    return await call_next(request)
                if request.method in ("GET", "HEAD") and _is_page(path):
                    return await call_next(request)
                return JSONResponse(
                    {"detail": "Create the admin account first.", "setup_required": True},
                    status_code=401,
                )
            # WebSocket connections are routed through the asgi protocol
            # branch and never reach BaseHTTPMiddleware; the /ws/events
            # handler does its own auth check.
            cookie = request.cookies.get(security_module.SESSION_COOKIE)
            api_key = request.headers.get("x-api-key") or request.query_params.get("api_key")
            identity = security_module.authenticate_request(cookie=cookie, api_key=api_key)
            if identity is None and path.startswith("/api/couch/") and couch_devices.device_for(request):
                # A linked TV's key: good on the couch API only. Its routes
                # check again; the admin ones refuse a TV's key.
                identity = "couch_device"
            if identity is None and security_module.local_bypass_applies(proxy.bypass_address(request)):
                identity = "local"
            if identity is None:
                # A signed-out browser opening a page (say /games) gets the
                # web app, which shows sign-in and comes back to the page.
                # Page paths only ever serve the app's shell, never data.
                if request.method in ("GET", "HEAD") and _is_page(path):
                    return await call_next(request)
                return JSONResponse(
                    {"detail": "Authentication required"},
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
                    {"detail": "That change came from another site, so Arcadarr refused it."},
                    status_code=403,
                )
            return await call_next(request)

    app.add_middleware(CrossSiteMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(AccessLogMiddleware)
    # Outermost: decides which address each request came from before
    # anything else looks (believes X-Forwarded-For only from
    # ARCADARR_TRUSTED_PROXIES).
    app.add_middleware(TrustedProxyMiddleware)

    for router in ROUTERS:
        app.include_router(router)

    @app.get("/api/system/health")
    async def health() -> dict:
        return _health_payload()

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics() -> str:
        return _render_metrics()

    @app.websocket("/ws/events")
    async def ws_events(websocket: WebSocket) -> None:
        if security_module.is_auth_required():
            cookie = websocket.cookies.get(security_module.SESSION_COOKIE)
            api_key = websocket.headers.get("x-api-key") or websocket.query_params.get("api_key")
            if security_module.authenticate_request(cookie=cookie, api_key=api_key) is None:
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
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/")
        async def index() -> FileResponse:
            return FileResponse(static_dir / "index.html")

        # PWA: manifest + service worker live at the root so the SW can
        # claim the whole origin scope. /favicon.svg is already served
        # from /assets via Vite's bundle, but the root request below
        # avoids a 404 when a freshly-installed PWA asks for it.
        @app.get("/manifest.webmanifest")
        async def manifest() -> FileResponse:
            path = static_dir / "manifest.webmanifest"
            return FileResponse(path, media_type="application/manifest+json")

        @app.get("/sw.js")
        async def service_worker() -> FileResponse:
            return FileResponse(
                static_dir / "sw.js",
                media_type="application/javascript",
                headers={"Service-Worker-Allowed": "/"},
            )

        @app.get("/favicon.svg")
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
                path = request.url.path
                if not (
                    path.startswith("/api/")
                    or path.startswith("/ws/")
                    or path == "/metrics"
                    or path.startswith("/assets/")
                ):
                    return FileResponse(static_dir / "index.html")
            return _JSONResponse(
                {"detail": exc.detail},
                status_code=exc.status_code,
                headers=getattr(exc, "headers", None),
            )

    return app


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
    except Exception as exc:  # pragma: no cover — exercised in degraded-state tests
        db_error = str(exc)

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

    lib = library_dir.status()
    lib_ok = lib["writable"]

    from .api.couch_link import server_name

    try:
        name = server_name()
    except Exception:  # pragma: no cover - the db check above reports it
        name = "Arcadarr"

    return {
        "status": "ok" if (db_ok and disk_ok) else "degraded",
        # How a RetroCouch TV scanning the network knows this is Arcadarr
        # with the couch API, and what to call it.
        "app": "arcadarr",
        "couch": True,
        "server_name": name,
        "version": __version__,
        "checks": {
            "db_write": {"ok": db_ok, "error": db_error},
            # A missing library is reported, not counted against "status":
            # Arcadarr still works without one (files stay where they land).
            "library": {
                "ok": lib_ok,
                "path": lib["path"],
                "exists": lib["exists"],
                "writable": lib["writable"],
                "source": lib["source"],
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


def _serve() -> None:
    uvicorn.run(
        "arcadarr.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        # TrustedProxyMiddleware (inside the app) handles X-Forwarded-*,
        # so uvicorn must not rewrite the address first.
        proxy_headers=False,
    )


def _reset_auth() -> None:
    """Forgotten-password recovery: clear the password, the main API key,
    the local-address opt-out and every session. Sign-in stays required,
    so the next visit shows "create your admin account"."""
    from . import security as _security
    from .db import init_db

    # The reset_auth_state helper writes to the Setting table, so the
    # DB has to exist. init_db is idempotent.
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    _security.reset_auth_state()
    print("Sign-in reset: the password, the main API key and the local-address setting")
    print("are cleared, and every browser is signed out. Sign-in is still required:")
    print("open Arcadarr and create a new admin account. Named API keys are kept.")
    print(f"Data dir: {settings.data_dir}")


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
        _reset_auth()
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
