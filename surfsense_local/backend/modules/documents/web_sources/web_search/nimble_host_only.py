"""Nimble, sent a query only at its own host and with no key.

Nimble's SDK builds its HTTP client to follow redirects, resending the query wherever it
is pointed; the user was asked about Nimble's host alone. WebRouter pins redirects off for
the other five vendors, and takes no client option for Nimble, so it is given one here.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx
from web_router._environment import environment
from web_router.constants_nimble import NIMBLE_SDK_BASE_URL
from web_router.providers.nimble import NimbleProvider

NIMBLE_HOST = urlsplit(NIMBLE_SDK_BASE_URL).hostname


@asynccontextmanager
async def nimble_on_its_host(
    transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[NimbleProvider]:
    """`transport` stands in for the network in tests."""
    # Built as a router with use_environment=False builds it: keyless, reading no key.
    with environment(False):
        nimble = NimbleProvider(allow_keyless=True)
    unredirected = httpx.AsyncClient(follow_redirects=False, transport=transport)
    # WebRouter is pinned to one version; the tests fail if this attribute moves.
    nimble._async_client = nimble._async_client.copy(http_client=unredirected)
    try:
        yield nimble
    finally:
        await nimble.aclose()
