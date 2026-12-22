"""The HTTP client a vendor's SDK searches through: to the vendor's own host, never
redirected, and with only the headers a keyless search needs.

The user is told a vendor gets their search and IP address. The SDKs add more on their
own: account ids and proxies from the environment, the machine's OS and runtime. A
header kept here is one this module names, so nothing else goes with the query.
"""

import httpx

# What every request carries; the vendor's helper names any it adds.
BASE_HEADERS = frozenset(
    {
        "host",
        "accept",
        "accept-encoding",
        "connection",
        "content-length",
        "content-type",
        "user-agent",
    }
)


class OtherHostError(httpx.RequestError):
    """A request to a host the user was not asked about; nothing was sent."""


def host_only_client(
    host: str,
    headers: frozenset[str],
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """`transport` stands in for the network in tests."""
    kept = BASE_HEADERS | headers

    async def only_what_the_search_needs(request: httpx.Request) -> None:
        if request.url.host != host:
            raise OtherHostError(f"not sent to {request.url.host}", request=request)
        for name in list(request.headers):
            if name.lower() not in kept:
                del request.headers[name]

    return httpx.AsyncClient(
        follow_redirects=False,
        transport=transport,
        event_hooks={"request": [only_what_the_search_needs]},
    )
