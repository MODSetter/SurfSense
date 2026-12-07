"""Tavily, sent a query only at its own host, with no key and no account of the user's.

Tavily's SDK reads TAVILY_PROJECT and TAVILY_ORG_ID even with no key, and sends them as
X-Project-ID and X-Tavily-Orgid; it reads TAVILY_HTTP_PROXY and TAVILY_HTTPS_PROXY too, and
leaves redirects to httpx. Someone who set those for another tool would have their searches
tagged with their Tavily organisation, so its client is replaced.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from web_router._environment import environment
from web_router.providers.tavily import TavilyProvider

from modules.documents.web_sources.web_search.host_only_client import (
    host_only_client,
)

TAVILY_HOST = "api.tavily.com"
# Keyless mode's own headers; the SDK sets both from its arguments, not the environment.
TAVILY_HEADERS = frozenset({"x-client-source", "x-tavily-access-mode"})


@asynccontextmanager
async def tavily_on_its_host(
    transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[TavilyProvider]:
    """`transport` stands in for the network in tests."""
    with environment(False):
        tavily = TavilyProvider(allow_keyless=True)
    # WebRouter is pinned to one version; the tests fail if these attributes move.
    sdk = tavily._async_client
    built = sdk._client
    client = host_only_client(TAVILY_HOST, TAVILY_HEADERS, transport)
    client.base_url = httpx.URL(sdk._api_base_url)
    client.headers.update(built.headers)
    sdk._client = client
    await built.aclose()
    try:
        yield tavily
    finally:
        await tavily.aclose()
