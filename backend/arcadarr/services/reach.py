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
