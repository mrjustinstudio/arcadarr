"""Cover-art download + local cache.

Files land at ``ARCADARR_DATA_DIR/covers/<game_id>.<ext>``. The
extension is derived from the response's ``Content-Type`` (or the URL
suffix as a fallback). The first cover at any of those paths wins —
we don't re-download once a cover is on disk unless the operator
clears the file or rotates via manual upload.

The download is sync but offered to callers via
:func:`download_cover_async`, which dispatches the blocking work to a
thread pool so the request handler can return immediately.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterable
from pathlib import Path

import httpx

from ..config import settings
from . import reach

MAX_BYTES = 8 * 1024 * 1024  # 8 MB upper limit
CHUNK = 64 * 1024
ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
CONTENT_TYPE_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def covers_dir() -> Path:
    settings.covers_dir.mkdir(parents=True, exist_ok=True)
    return settings.covers_dir


def existing_cover(game_id: int) -> Path | None:
    """Return the cached cover path for ``game_id`` if one exists."""
    base = covers_dir() / str(game_id)
    for ext in ALLOWED_EXTS:
        p = base.with_suffix(ext)
        if p.exists():
            return p
    return None


def remove_cover(game_id: int) -> None:
    p = existing_cover(game_id)
    if p is not None:
        p.unlink(missing_ok=True)


def _ext_from_response(response: httpx.Response, fallback_url: str) -> str:
    ct = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
    if ct in CONTENT_TYPE_EXT:
        return CONTENT_TYPE_EXT[ct]
    # Fall back to the URL suffix.
    m = re.search(r"\.(jpg|jpeg|png|webp|gif)(?:\?|$)", fallback_url, re.IGNORECASE)
    if m:
        return f".{m.group(1).lower().replace('jpeg', 'jpg')}"
    return ".jpg"  # safest default for cover art


def download_cover(game_id: int, url: str, *, timeout: float = 15.0) -> Path | None:
    """Pull ``url`` and write it next to other covers as
    ``<game_id>.<ext>``. Returns the saved path, or ``None`` on
    failure / oversize / non-image response."""
    if not url:
        return None
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as h:
            with h.stream("GET", url) as res:
                if res.status_code >= 400:
                    return None
                ext = _ext_from_response(res, url)
                target = covers_dir() / f"{game_id}{ext}"
                tmp = target.with_suffix(target.suffix + ".part")
                total = 0
                with tmp.open("wb") as fh:
                    for chunk in res.iter_bytes(CHUNK):
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > MAX_BYTES:
                            tmp.unlink(missing_ok=True)
                            return None
                        fh.write(chunk)
                # Drop any older cover at a different extension before
                # finalising so /api/games/{id}/cover lands on the new one.
                for sibling_ext in ALLOWED_EXTS:
                    if sibling_ext == ext:
                        continue
                    sibling = covers_dir() / f"{game_id}{sibling_ext}"
                    sibling.unlink(missing_ok=True)
                tmp.replace(target)
                return target
    except (*reach.SEND_ERRORS, OSError):
        return None


async def download_cover_async(game_id: int, url: str | None) -> Path | None:
    """asyncio-friendly wrapper. Used when a Game is created with a
    ``cover_url`` so the download runs concurrently with the response."""
    if not url:
        return None
    return await asyncio.to_thread(download_cover, game_id, url)


def save_uploaded_cover(game_id: int, content: bytes, content_type: str | None) -> Path | None:
    """Used by ``POST /api/games/{id}/cover`` to accept a manual
    upload. Validates content type + size before writing."""
    if not content:
        return None
    if len(content) > MAX_BYTES:
        return None
    ct = (content_type or "").split(";")[0].strip().lower()
    ext = CONTENT_TYPE_EXT.get(ct)
    if ext is None:
        return None
    target = covers_dir() / f"{game_id}{ext}"
    for sibling_ext in ALLOWED_EXTS:
        if sibling_ext == ext:
            continue
        sibling = covers_dir() / f"{game_id}{sibling_ext}"
        sibling.unlink(missing_ok=True)
    target.write_bytes(content)
    return target


def games_with_remote_cover(games: Iterable) -> list:
    """Convenience for callers that want to bulk-download covers."""
    return [g for g in games if getattr(g, "cover_url", None) and not existing_cover(g.id)]
