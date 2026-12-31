"""JSON from outside Arcadarr (another app's answer, a TV, a list), read with
a nesting limit of its own.

Python's json gives up on very deep nesting with a RecursionError in some
versions and reads it in others (3.15), so neither can be counted on to
refuse ``[[[[…]]]]`` 100,000 deep. Here the depth is counted first, outside
strings, and anything deeper than MAX_DEPTH is refused as a ValueError, the
same error malformed JSON gives, so callers that handle one handle both.
"""

from __future__ import annotations

import json
import re
from typing import Any

# Far deeper than any real answer Arcadarr reads (a few levels each).
MAX_DEPTH = 64

# A string runs to its closing quote, or to the end of the data when it has
# none (broken JSON, which json.loads then refuses). Possessive, so each
# byte is looked at once: with a plain "...*" an unclosed string full of \"
# was tried again from every quote, quadratic (a megabyte took minutes).
_STRING = re.compile(rb'"(?:[^"\\]++|\\.)*+(?:"|\\?\Z)', re.DOTALL)
_NOT_BRACKET = re.compile(rb"[^\[\]{}]+")


class TooDeep(ValueError):
    """The JSON is nested deeper than MAX_DEPTH."""


def depth(data: bytes | str) -> int:
    """How deep ``data`` nests, strings not counted."""
    raw = data.encode("utf-8", "surrogatepass") if isinstance(data, str) else bytes(data)
    brackets = _NOT_BRACKET.sub(b"", _STRING.sub(b"", raw))
    level = deepest = 0
    for b in brackets:
        if b in b"[{":
            level += 1
            if level > deepest:
                deepest = level
        else:
            level -= 1
    return deepest


def loads(data: bytes | str, *, max_depth: int = MAX_DEPTH) -> Any:
    if depth(data) > max_depth:
        raise TooDeep(f"JSON nested deeper than {max_depth} levels")
    try:
        return json.loads(data)
    except RecursionError as e:  # an older Python, deeper than its stack
        raise TooDeep("JSON nested too deep") from e


def of(response) -> Any:
    """``response.json()``, with the nesting limit (an httpx Response).
    Something without the bytes (a test's stand-in) is asked for its JSON."""
    content = getattr(response, "content", None)
    if not isinstance(content, (bytes, bytearray)):
        return response.json()
    return loads(content)
