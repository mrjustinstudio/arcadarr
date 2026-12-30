"""Why an outside server couldn't be reached, in words for the page.

httpx's own error text can hold internal addresses, proxy settings or a
library's wording, so the page gets one of these instead and the log keeps
the rest.
"""

from __future__ import annotations

import httpx

from ..words import tr


def why(e: httpx.HTTPError) -> str:
    if isinstance(e, httpx.TimeoutException):
        return tr("it didn't answer in time")
    if isinstance(e, httpx.ConnectError):
        return tr("couldn't connect (check the address, and that it's running)")
    if isinstance(e, httpx.TooManyRedirects):
        return tr("it sent too many redirects")
    if isinstance(e, httpx.HTTPStatusError):
        return tr("it answered HTTP {status_code}", status_code=int(e.response.status_code))
    return tr("the connection failed")
