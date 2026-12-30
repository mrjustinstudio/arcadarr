"""URL base: serve Arcadarr under a sub-path such as ``/arcadarr``.

Set ``ARCADARR_URL_BASE`` or Settings > General (``server.url_base``);
the environment variable wins. Read once when the app is built, so a
change takes effect after a restart (as in Radarr and Sonarr). Empty, the
default, serves at the root and changes nothing.

``UrlBaseMiddleware`` sits outside everything else. A request for
``<base>/x`` gets ``root_path`` set to the base, and Starlette routes it
as ``/x`` (code that checks paths uses ``route_path``), so every route
(the API, /docs, /metrics, /ws/events, the calendar feed, RetroCouch's
/api/couch) works under the base with no other change. A
request without the base is served as before, so a proxy that strips the
prefix itself works too; only ``/`` is redirected to ``<base>/``.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

SETTING_KEY = "server.url_base"

# The base in use, set by main.create_app.
ACTIVE = ""


def normalize(value: object) -> str:
    """ "arcadarr", "/arcadarr/" -> "/arcadarr"; "", "/" or None -> ""."""
    text = str(value or "").strip()
    parts = [p for p in text.split("/") if p]
    if not parts:
        return ""
    if any(p in (".", "..") or not re.fullmatch(r"[A-Za-z0-9._~!$&'()*+,;=:@%-]+", p) for p in parts):
        raise ValueError(f"Not a usable URL base: {text!r}")
    return "/" + "/".join(parts)


def from_env() -> str:
    from .config import settings

    try:
        return normalize(settings.url_base)
    except ValueError:
        return ""


def saved() -> str:
    """The Settings > General value (raw, as typed)."""
    from . import runtime_config

    try:
        return str(runtime_config.get_with_fallback(SETTING_KEY, None) or "")
    except Exception:  # noqa: BLE001 - no database yet on a first start
        return ""


def resolve() -> str:
    """The base the next start will use: the env var, else the setting."""
    env = from_env()
    if env:
        return env
    try:
        return normalize(saved())
    except ValueError:
        return ""


def route_path(request) -> str:
    """The request's path without the URL base ("/api/x" under /arcadarr)."""
    from starlette._utils import get_route_path

    return get_route_path(request.scope) or "/"


def prefix(path: str) -> str:
    """ "/api/x" -> "<base>/api/x" for URLs Arcadarr hands to clients."""
    if not path or not path.startswith("/") or not ACTIVE:
        return path
    return ACTIVE + path


_ASSET_ATTR = re.compile(r'((?:href|src)=")(?:\./|/(?!/))')


def render_index(index_file: Path, base: str) -> str:
    """The web app's index.html with its asset links under ``base`` and
    the base in a meta tag for the app to read."""
    text = index_file.read_text(encoding="utf-8")
    text = _ASSET_ATTR.sub(lambda m: f"{m.group(1)}{base}/", text)
    meta = f'<meta name="arcadarr-base" content="{html.escape(base, quote=True)}" />'
    if "<head>" in text:
        return text.replace("<head>", f"<head>\n    {meta}", 1)
    return meta + "\n" + text


def render_manifest(manifest_file: Path, base: str) -> str:
    data = json.loads(manifest_file.read_text(encoding="utf-8"))
    if base:
        for key in ("start_url", "scope", "id"):
            if isinstance(data.get(key), str) and data[key].startswith("/"):
                data[key] = base + data[key]
        for icon in data.get("icons", []) or []:
            src = icon.get("src")
            if isinstance(src, str) and src.startswith("/") and not src.startswith("//"):
                icon["src"] = base + src
    return json.dumps(data, indent=2)


class UrlBaseMiddleware:
    def __init__(self, app, base: str) -> None:
        self.app = app
        self.base = base

    async def __call__(self, scope, receive, send):
        base = self.base
        if not base or scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        if path == base:
            # "/arcadarr" -> "/arcadarr/", so the app's own "/" matches.
            scope = dict(scope, path=base + "/", raw_path=(base + "/").encode("utf-8"), root_path=base)
        elif path.startswith(base + "/"):
            # Starlette routes on the path minus root_path (as for a mount).
            scope = dict(scope, root_path=base)
        elif path == "/" and scope["type"] == "http" and scope.get("method") in ("GET", "HEAD"):
            query = scope.get("query_string", b"").decode("latin-1")
            location = base + "/" + (f"?{query}" if query else "")
            await send(
                {
                    "type": "http.response.start",
                    "status": 307,
                    "headers": [(b"location", location.encode("latin-1")), (b"content-length", b"0")],
                }
            )
            await send({"type": "http.response.body", "body": b""})
            return
        await self.app(scope, receive, send)
