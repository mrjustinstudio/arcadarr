"""Why an outside server couldn't be reached, in words for the page.

httpx's own error text can hold internal addresses, proxy settings or a
library's wording, so the page gets one of these instead and the log keeps
the rest.
"""

from __future__ import annotations

import httpx

from ..words import tr

# What sending a request to an address someone typed can raise. httpx's own
# errors don't cover two of them: an address it can't parse (InvalidURL, for
# "http://[::1") and a header value outside ASCII (UnicodeEncodeError, for a
# token with an accent). Both were 500s (Schemathesis, Dec 30).
SEND_ERRORS: tuple[type[Exception], ...] = (httpx.HTTPError, httpx.InvalidURL, UnicodeError)


def why(e: Exception) -> str:
    if isinstance(e, httpx.InvalidURL):
        return tr("the address isn't a web address it can use")
    if isinstance(e, UnicodeError):
        return tr("a setting has a character it can't send (use plain letters and numbers)")
    if isinstance(e, httpx.TimeoutException):
        return tr("it didn't answer in time")
    if isinstance(e, httpx.ConnectError):
        return tr("couldn't connect (check the address, and that it's running)")
    if isinstance(e, httpx.TooManyRedirects):
        return tr("it sent too many redirects")
    if isinstance(e, httpx.HTTPStatusError):
        return tr("it answered HTTP {status_code}", status_code=int(e.response.status_code))
    return tr("the connection failed")


def address_problem(url: str) -> str | None:
    """None when ``url`` is a web address a request can be sent to;
    otherwise why not, in words. For checking an address when it's saved,
    so a typo is a setting to fix, not "couldn't reach" later."""
    text = (url or "").strip()
    if any(ord(c) < 32 or ord(c) == 127 for c in text) or " " in text:
        return tr("A web address can't have spaces or control characters in it.")
    try:
        parsed = httpx.URL(text)
    except (httpx.InvalidURL, UnicodeError, ValueError):
        return tr("That isn't a web address (it should look like https://example.com/...).")
    if parsed.scheme not in ("http", "https") or not parsed.host:
        return tr("That isn't a web address (it should look like https://example.com/...).")
    return None


def header_problem(value: str) -> str | None:
    """None when ``value`` can be sent as a header value; otherwise why not."""
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return tr("A header can't have line breaks or control characters in it.")
    try:
        value.encode("ascii")
    except UnicodeEncodeError:
        return tr("A header can only use plain letters, numbers and symbols (no accents).")
    return None
