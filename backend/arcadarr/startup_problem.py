"""The page shown when Arcadarr can't open its database.

``main.lifespan`` catches a ``migrations.StartupProblem`` from ``init_db``
(a database from a newer Arcadarr, a backup before an upgrade that failed,
or an upgrade that stopped) and keeps the server running with nothing
else started. This middleware then answers every request without touching
the database:

- a page: a plain, self-contained page saying what happened and what to do
  (it can't use the web app, which needs the API);
- ``/api/system/health``: 503 with ``status: "error"`` and the problem's
  kind, so monitors and RetroCouch TVs see it;
- the rest of the API: 503 with the same sentence as ``detail``.

The page is open to anyone who reaches the server (sign-in needs the
database), so it shows no paths or raw errors: those go to the logs.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json

from . import __version__

_STYLE = """  :root { color-scheme: light dark; --page:#f4f4f5; --card:#fff; --line:#e4e4e7; --text:#18181b;
          --quiet:#52525b; --amber:#b45309; }
  @media (prefers-color-scheme: dark) {
    :root { --page:#09090b; --card:#18181b; --line:#27272a; --text:#e4e4e7; --quiet:#a1a1aa;
            --amber:#fbbf24; }
  }
  body { margin:0; background:var(--page); color:var(--text); font:16px/1.5 system-ui, -apple-system,
         "Segoe UI", Roboto, sans-serif; display:flex; min-height:100vh; align-items:center;
         justify-content:center; padding:16px; box-sizing:border-box; }
  main { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:24px;
         max-width:640px; width:100%; box-sizing:border-box; }
  .tag { color:var(--amber); font-size:14px; font-weight:600; margin:0 0 8px; }
  h1 { font-size:24px; line-height:1.3; margin:0 0 12px; }
  p { margin:0 0 12px; }
  ol { margin:0 0 16px; padding-left:24px; }
  li { margin-bottom:8px; }
  .quiet { color:var(--quiet); font-size:14px; margin:0; }
  code { font-family:ui-monospace, SFMono-Regular, Consolas, monospace; font-size:14px; }
"""

# The main CSP allows no inline styles, so this page sends its own, which
# allows exactly this one style block by its hash.
_HASH = base64.b64encode(hashlib.sha256(_STYLE.encode()).digest()).decode()
CSP = (
    f"default-src 'none'; style-src 'sha256-{_HASH}'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)

_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Arcadarr can't start</title>
<style>{style}</style>
</head>
<body>
<main>
  <p class="tag">Arcadarr {version} didn't start</p>
  <h1>{title}</h1>
  <p>{detail}</p>
  <ol>{steps}</ol>
  <p class="quiet">This page stays until Arcadarr is restarted.</p>
</main>
</body>
</html>
"""


def render_page(problem) -> str:
    steps = "".join(f"<li>{_code(html.escape(s))}</li>" for s in problem.steps)
    return _PAGE.format(
        style=_STYLE,
        version=html.escape(__version__),
        title=html.escape(problem.title),
        detail=html.escape(problem.public_detail()),
        steps=steps,
    )


def _code(text: str) -> str:
    """Show the restore command as code."""
    cmd = "arcadarr restore &lt;backup file&gt;"
    other = "arcadarr restore &lt;the backup named above&gt;"
    for c in (cmd, other):
        text = text.replace(c, f"<code>{c}</code>")
    return text


def payload(problem) -> dict:
    return {
        "status": "error",
        "app": "arcadarr",
        "version": __version__,
        "problem": problem.kind,
        "detail": f"{problem.title}. {problem.public_detail()}",
    }


class StartupProblemMiddleware:
    """Pure ASGI, so it also refuses WebSockets and adds nothing to normal
    requests beyond one attribute lookup."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        problem = getattr(scope["app"].state, "startup_problem", None) if "app" in scope else None
        if problem is None:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1013})
            return
        path = scope.get("path", "")
        from . import url_base

        base = url_base.ACTIVE
        if base and (path == base or path.startswith(base + "/")):
            path = path[len(base) :] or "/"
        if path == "/api" or path.startswith("/api/") or path == "/metrics":
            body = json.dumps(payload(problem)).encode()
            ctype = b"application/json"
        else:
            body = render_page(problem).encode()
            ctype = b"text/html; charset=utf-8"
        await send(
            {
                "type": "http.response.start",
                "status": 503,
                "headers": [
                    (b"content-type", ctype),
                    (b"content-length", str(len(body)).encode()),
                    (b"cache-control", b"no-store"),
                    (b"retry-after", b"60"),
                    # Outside SecurityHeadersMiddleware, so set here.
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"content-security-policy", CSP.encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
