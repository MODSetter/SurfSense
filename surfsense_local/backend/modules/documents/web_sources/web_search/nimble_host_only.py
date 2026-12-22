"""Nimble, sent a query only at its own host, with no key and nothing about the machine.

Nimble's SDK builds its HTTP client to follow redirects, resending the query wherever it
is pointed, and adds the machine's OS, architecture and Python runtime to every request
(its X-Stainless headers). WebRouter takes no client option for Nimble, so it is given one.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx
from web_router._environment import environment
from web_router.constants_nimble import NIMBLE_SDK_BASE_URL
from web_router.providers.nimble import NimbleProvider

from modules.documents.web_sources.web_search.host_only_client import (
    host_only_client,
)

NIMBLE_HOST = urlsplit(NIMBLE_SDK_BASE_URL).hostname
# The SDK's own default, so a CLIENT_SOURCE set for another tool is not sent.
CLIENT_SOURCE = "sdk"
NIMBLE_HEADERS = frozenset({"x-client-source"})


@asynccontextmanager
async def nimble_on_its_host(
    transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[NimbleProvider]:
    """`transport` stands in for the network in tests."""
    # Built as a router with use_environment=False builds it: keyless, reading no key,
    # host or header from the environment.
    with environment(False):
        nimble = NimbleProvider(allow_keyless=True)
    client = host_only_client(NIMBLE_HOST, NIMBLE_HEADERS, transport)
    # WebRouter is pinned to one version; the tests fail if this attribute moves.
    nimble._async_client = nimble._async_client.copy(
        http_client=client, client_source=CLIENT_SOURCE
    )
    try:
        yield nimble
    finally:
        await nimble.aclose()
