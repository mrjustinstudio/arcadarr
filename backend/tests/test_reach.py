"""A failed connection is told in words, never in httpx's own text (which
can hold internal addresses or proxy settings): services/reach.py."""

from __future__ import annotations

import httpx
import pytest

from arcadarr.services import reach

SECRET = "proxy.internal:3128 user:hunter2"
REQUEST = httpx.Request("GET", "http://example.test/")


@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectTimeout(SECRET, request=REQUEST),
        httpx.ConnectError(SECRET, request=REQUEST),
        httpx.TooManyRedirects(SECRET, request=REQUEST),
        httpx.HTTPStatusError(SECRET, request=REQUEST, response=httpx.Response(503, request=REQUEST)),
        httpx.ProxyError(SECRET, request=REQUEST),
    ],
)
def test_why_never_repeats_the_error_text(error):
    words = reach.why(error)
    assert words and SECRET not in words and "hunter2" not in words


def test_an_import_list_that_cant_be_reached_says_why_in_words():
    from arcadarr.import_lists.base import ImportListError, get_json

    def refuse(request):
        raise httpx.ConnectError(SECRET, request=request)

    with httpx.Client(transport=httpx.MockTransport(refuse)) as client, pytest.raises(ImportListError) as e:
        get_json(client, "http://list.test/games.json")
    assert "couldn't connect" in str(e.value) and SECRET not in str(e.value)
