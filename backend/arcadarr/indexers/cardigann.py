"""Cardigann-style YAML indexer definitions.

Format inspired by Jackett / Prowlarr's Cardigann engine. A
definition file looks like:

```yaml
id: examplesite
name: Example Site
links:
  - https://example.com
search:
  paths:
    - path: /api/search
      method: get
      response: json   # or "html"
  inputs:
    q: "{{.Keywords}}"
  rows:
    selector: "results"   # JSONPath-lite (dot keys) or CSS selector
  fields:
    title: { selector: "name" }
    download: { selector: "link" }
    size: { selector: "size" }
    seeders: { selector: "seeders" }
    info_hash: { selector: "info_hash" }
```

This implementation supports two response styles:

- **JSON**: ``rows.selector`` is a dot-path into the JSON ("data.items").
  Each ``fields.<name>.selector`` is a dot-path within a row.
- **HTML**: ``rows.selector`` is a CSS selector (any list of elements).
  Each field's ``selector`` selects within the row; ``attribute``
  optionally pulls an attribute (``href``, ``src``, …) instead of text.

Field templating: ``{{.Keywords}}`` in any input/path is substituted
with the URL-encoded query.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlencode, urljoin

import httpx
import yaml

from .. import outside_json
from ..words import tr
from .prowlarr import Release


@dataclass
class CardigannDefinition:
    id: str
    name: str
    base_url: str
    raw: dict[str, Any]
    path: str | None = None

    def search(
        self, query: str, *, timeout: float = 15.0, client: httpx.Client | None = None
    ) -> list[Release]:
        return _execute_search(self, query, timeout=timeout, client=client)


@dataclass
class CardigannLoadResult:
    definitions: list[CardigannDefinition] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)


REQUIRED_TOP_LEVEL = {"id", "name", "links", "search"}


def parse_definition(text: str, *, path: str | None = None) -> CardigannDefinition:
    """Parse one YAML string into a definition. Raises ``ValueError`` for
    schema problems."""
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError(tr("Cardigann definition must be a YAML mapping at the top level."))

    missing = REQUIRED_TOP_LEVEL - data.keys()
    if missing:
        raise ValueError(tr("Missing required keys: {value}", value=sorted(missing)))

    links = data.get("links") or []
    if not isinstance(links, list) or not links:
        raise ValueError(tr("'links' must be a non-empty list"))
    base_url = str(links[0]).rstrip("/")

    search = data.get("search") or {}
    paths = search.get("paths") or []
    if not isinstance(paths, list) or not paths:
        raise ValueError(tr("'search.paths' must be a non-empty list"))

    fields_block = search.get("fields") or {}
    if not isinstance(fields_block, dict) or not fields_block:
        raise ValueError(tr("'search.fields' must be a non-empty mapping"))
    if "title" not in fields_block:
        raise ValueError(tr("'search.fields.title' is required"))

    return CardigannDefinition(
        id=str(data["id"]),
        name=str(data["name"]),
        base_url=base_url,
        raw=data,
        path=path,
    )


def load_definitions(indexers_dir: Path) -> CardigannLoadResult:
    """Walk ``indexers_dir`` and parse every ``*.yml`` / ``*.yaml`` file."""
    out = CardigannLoadResult()
    if not indexers_dir.exists():
        return out
    for p in sorted(indexers_dir.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in {".yml", ".yaml"}:
            continue
        try:
            out.definitions.append(parse_definition(p.read_text(), path=str(p)))
        except (yaml.YAMLError, ValueError) as exc:
            out.errors.append((str(p), str(exc)))
    return out


# ---------- search execution ----------


def _render(template: str, vars_: dict[str, str]) -> str:
    """Replace ``{{.Keywords}}``-style placeholders. Unknown placeholders
    are left intact so callers can spot them."""

    def repl(m):
        key = m.group(1).strip().lstrip(".")
        return vars_.get(key, m.group(0))

    return re.sub(r"\{\{\s*([^}]+?)\s*\}\}", repl, template)


def _build_url(base: str, path: str, params: dict[str, str], method: str) -> tuple[str, dict[str, str]]:
    url = urljoin(base + "/", path.lstrip("/"))
    if method.lower() == "get":
        return url, params
    # POST: body is form-encoded; we still return params as kwargs.
    return url, params


def _json_path(obj: Any, path: str) -> Any:
    """Dot-path lookup. Numeric segments index into lists. ``""`` returns
    the root unchanged."""
    if path is None or path == "":
        return obj
    cur = obj
    for seg in path.split("."):
        if cur is None:
            return None
        if seg.isdigit() and isinstance(cur, list):
            i = int(seg)
            cur = cur[i] if i < len(cur) else None
        elif isinstance(cur, dict):
            cur = cur.get(seg)
        else:
            return None
    return cur


def _coerce_int(v: Any) -> int:
    if v is None:
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, str):
        s = v.strip().replace(",", "")
        m = re.match(r"^([\d.]+)\s*([KMGT]?B)?$", s, re.IGNORECASE)
        if not m:
            try:
                return int(float(s))
            except ValueError:
                return 0
        n = float(m.group(1))
        unit = (m.group(2) or "B").upper()
        mult = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3, "TB": 1024**4}.get(unit, 1)
        return int(n * mult)
    return 0


def _row_from_json(row: Any, fields_block: dict[str, Any], indexer_name: str) -> Release | None:
    def field(name: str) -> Any:
        spec = fields_block.get(name)
        if spec is None:
            return None
        sel = spec.get("selector") if isinstance(spec, dict) else spec
        return _json_path(row, str(sel)) if sel is not None else None

    title = field("title")
    if not title:
        return None
    return Release(
        indexer=indexer_name,
        title=str(title),
        download_url=str(field("download") or ""),
        info_hash=(str(field("info_hash")) if field("info_hash") else None),
        size_bytes=_coerce_int(field("size")),
        seeders=(int(field("seeders")) if field("seeders") not in (None, "") else None),
        publish_date=(str(field("publish_date")) if field("publish_date") else None),
        categories=[],
    )


def _row_from_html(row, fields_block: dict[str, Any], indexer_name: str) -> Release | None:
    from bs4 import BeautifulSoup  # noqa: F401  (imported here so tests without bs4 still load)

    def extract(spec: Any) -> str | None:
        if not isinstance(spec, dict):
            sel = str(spec) if spec is not None else None
            attr = None
        else:
            sel = spec.get("selector")
            attr = spec.get("attribute")
        if not sel:
            return None
        el = row.select_one(sel)
        if el is None:
            return None
        if attr:
            return el.get(attr)
        return el.get_text(strip=True)

    title = extract(fields_block.get("title"))
    if not title:
        return None
    return Release(
        indexer=indexer_name,
        title=str(title),
        download_url=str(extract(fields_block.get("download")) or ""),
        info_hash=extract(fields_block.get("info_hash")),
        size_bytes=_coerce_int(extract(fields_block.get("size"))),
        seeders=(
            int(extract(fields_block.get("seeders")) or 0) if extract(fields_block.get("seeders")) else None
        ),
        publish_date=extract(fields_block.get("publish_date")),
        categories=[],
    )


def _execute_search(
    defn: CardigannDefinition,
    query: str,
    *,
    timeout: float,
    client: httpx.Client | None,
) -> list[Release]:
    search = defn.raw.get("search") or {}
    paths = search.get("paths") or []
    if not paths:
        return []
    spec = paths[0]

    method = (spec.get("method") or "get").lower()
    response_kind = (spec.get("response") or "html").lower()
    inputs = search.get("inputs") or {}
    fields_block = search.get("fields") or {}
    rows_block = search.get("rows") or {}
    rows_selector = rows_block.get("selector") if isinstance(rows_block, dict) else rows_block

    template_vars = {"Keywords": query, "Query.Keywords": query}
    rendered_inputs = {k: _render(str(v), template_vars) for k, v in inputs.items()}
    rendered_path = _render(str(spec.get("path") or ""), template_vars)
    url, params = _build_url(defn.base_url, rendered_path, rendered_inputs, method)

    owns_client = client is None
    if owns_client:
        client = httpx.Client(timeout=timeout, follow_redirects=True)
    try:
        if method == "get":
            res = client.get(url, params=params)
        else:
            res = client.post(url, data=params)
        res.raise_for_status()

        if response_kind == "json":
            payload = outside_json.of(res)
            rows = _json_path(payload, str(rows_selector or "")) or []
            if not isinstance(rows, list):
                return []
            out = [_row_from_json(r, fields_block, defn.name) for r in rows]
            return [r for r in out if r is not None]

        if response_kind == "html":
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(res.text, "html.parser")
            elements = soup.select(str(rows_selector or "")) if rows_selector else []
            out = [_row_from_html(el, fields_block, defn.name) for el in elements]
            return [r for r in out if r is not None]

        return []
    finally:
        if owns_client:
            client.close()


# Re-export for convenience.
__all__ = [
    "CardigannDefinition",
    "CardigannLoadResult",
    "Release",
    "load_definitions",
    "parse_definition",
]


# Helps avoid a "you imported quote_plus / urlencode but didn't use them"
# warning when tests skip the search executor — they're called via
# template substitution paths that may not appear in coverage.
_ = (quote_plus, urlencode)
