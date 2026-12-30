"""Configurable token-based ROM path rendering.

Tokens (CLAUDE.md spec):

    {platform_folder}  Platform.folder_name
    {title}            Game.title
    {year}             Game.release_date.year (or "")
    {region}           Edition.region
    {revision}         Edition.revision (or "")
    {publisher}        Game.publisher (or "")
    {developer}        Game.developer (or "")
    {verification}     Edition.verification_status (or "unverified")
    {ext}              Source-file extension (with leading dot)

Pure function. Bad templates (unknown tokens, missing required pieces)
fall back to a safe default rather than breaking the import pipeline.
Path components are sanitised: forward / back slashes inside a single
token become spaces, and a small set of platform-unsafe characters
(``< > : " | ? *``) are stripped or replaced.

The default template is::

    {platform_folder}/{title} ({year}) [{region}]{ext}

`render_path` always returns a *relative* path. Callers join it onto
``library_dir`` (or wherever they're staging files) themselves.
"""

from __future__ import annotations

import re
from pathlib import Path

DEFAULT_TEMPLATE = "{platform_folder}/{title} ({year}) [{region}]{ext}"
SAFE_FALLBACK_TEMPLATE = "{platform_folder}/{title}{ext}"

# Tokens we know about. Anything else in a template falls back.
KNOWN_TOKENS: set[str] = {
    "platform_folder",
    "title",
    "year",
    "region",
    "revision",
    "publisher",
    "developer",
    "verification",
    "ext",
}

_INVALID_CHARS = re.compile(r'[<>:"|?*\x00-\x1f\x7f]')
_TOKEN_PAT = re.compile(r"\{([a-z_]+)\}")


def _sanitize_component(s: str) -> str:
    """Make a single path *component* safe. Slashes inside the value are
    turned into spaces so a stray forward slash in a title can't carve
    a new directory level."""
    out = (s or "").replace("/", " ").replace("\\", " ")
    out = _INVALID_CHARS.sub("", out)
    out = re.sub(r"\s+", " ", out).strip()
    if out and set(out) == {"."}:
        # "." or ".." (a title, publisher or developer from metadata) would
        # climb out of the library folder.
        out = "_"
    return out


def _expand(template: str, tokens: dict[str, str]) -> str:
    """Lower-level template expansion. Unknown tokens raise ``KeyError``
    so ``render_path`` can fall back to a safe template."""

    def repl(m: re.Match) -> str:
        name = m.group(1)
        if name not in KNOWN_TOKENS:
            raise KeyError(name)
        return tokens.get(name, "") or ""

    return _TOKEN_PAT.sub(repl, template)


def render_path(
    template: str | None,
    tokens: dict[str, str],
    *,
    safe_fallback: str | None = None,
) -> Path:
    """Render a ROM destination path from a token-templated string.

    Empty optional tokens (year, region, revision, publisher, …) collapse
    cleanly: ``"My Game (None) [USA]"`` becomes ``"My Game [USA]"``.
    Unknown tokens trigger the fallback template instead of crashing.
    """
    template = template or DEFAULT_TEMPLATE
    fallback = safe_fallback or SAFE_FALLBACK_TEMPLATE

    # Sanitise every value-bearing token so a stray slash inside a title
    # can't carve a new directory level. ``platform_folder`` is the only
    # token allowed to contain a path separator, since CLAUDE.md folder
    # names are explicitly multi-segment (e.g. "Sega - Mega Drive").
    safe_tokens = dict(tokens)
    for k in list(safe_tokens.keys()):
        if k in {"platform_folder", "ext"}:
            continue
        safe_tokens[k] = _sanitize_component(str(safe_tokens.get(k) or ""))

    try:
        rendered = _expand(template, safe_tokens)
    except KeyError:
        rendered = _expand(fallback, safe_tokens)

    # Collapse leftover artefacts from missing optional tokens:
    #   "Title () [USA]"  -> "Title [USA]"
    #   "Title () []"      -> "Title"
    rendered = re.sub(r"\(\s*\)", "", rendered)
    rendered = re.sub(r"\[\s*\]", "", rendered)
    rendered = re.sub(r"\{\s*\}", "", rendered)
    rendered = re.sub(r"\s+", " ", rendered)

    parts = [p for p in rendered.split("/") if p.strip()]
    safe_parts = [_sanitize_component(p) for p in parts]
    safe_parts = [p for p in safe_parts if p]
    if not safe_parts:
        # Pathologically empty template — rather than return ``Path('.')``
        # which would silently overwrite the library root, fall back hard.
        safe_parts = [_sanitize_component(tokens.get("title", "Untitled")) or "Untitled"]
        if tokens.get("ext"):
            safe_parts[-1] += tokens["ext"]
    else:
        # If the last component lost its extension during sanitization
        # (e.g. operator omitted ``{ext}``), append it.
        ext = tokens.get("ext") or ""
        if ext and not safe_parts[-1].endswith(ext):
            safe_parts[-1] += ext

    return Path(*safe_parts)


def tokens_for(*, game, platform, edition, src: Path) -> dict[str, str]:
    """Build the token dict from ORM rows + the source file path.

    Loose-typed by design: callers pass either ORM instances or anything
    with the right attribute names. Editions and games may be partly
    populated when this is called early in the pipeline, so attribute
    misses fall back to ``""``.
    """
    year = ""
    rd = getattr(game, "release_date", None)
    if rd is not None:
        year = str(getattr(rd, "year", "") or "")
    return {
        "platform_folder": _sanitize_component(getattr(platform, "folder_name", "") or ""),
        "title": _sanitize_component(getattr(game, "title", "") or ""),
        "year": year,
        "region": _sanitize_component(getattr(edition, "region", "") or ""),
        "revision": _sanitize_component(getattr(edition, "revision", "") or ""),
        "publisher": _sanitize_component(getattr(game, "publisher", "") or ""),
        "developer": _sanitize_component(getattr(game, "developer", "") or ""),
        "verification": str(getattr(edition, "verification_status", "") or ""),
        "ext": src.suffix or "",
    }
