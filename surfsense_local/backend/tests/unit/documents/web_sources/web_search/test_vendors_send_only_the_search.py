"""The six real vendors, over a stand-in network: each is sent the query at its own host
only, with no key, no account id, nothing about the machine, not through Tavily's own
proxy variables, and never where a redirect points. A system proxy (`HTTPS_PROXY`) is
not set here: the client keeps httpx's `trust_env`, like the SearXNG search.

The network is stood in for below every vendor's client, so nothing leaves the machine.
"""

import httpx
import pytest

from modules.documents.web_sources.web_search.searxng import SearchFailedError
from modules.documents.web_sources.web_search.webrouter_hosts import WEBROUTER_HOSTS
from modules.documents.web_sources.web_search.webrouter_search import webrouter_page
from modules.egress.service import EgressDeniedError

pytestmark = pytest.mark.unit

# Set for other tools: none may reach a vendor, and none may change where a query goes.
OTHER_TOOLS = {
    "NIMBLE_API_KEY": "key-for-nimble",
    "TAVILY_API_KEY": "key-for-tavily",
    "YDC_API_KEY": "key-for-you",
    "EXA_API_KEY": "key-for-exa",
    "PARALLEL_API_KEY": "key-for-parallel",
    "KEENABLE_API_KEY": "key-for-keenable",
    "TAVILY_PROJECT": "project-of-the-user",
    "TAVILY_ORG_ID": "organisation-of-the-user",
    "TAVILY_HTTP_PROXY": "http://proxy-of-the-user.example:3128",
    "TAVILY_HTTPS_PROXY": "http://proxy-of-the-user.example:3128",
    "CLIENT_SOURCE": "source-of-another-tool",
    "NIMBLE_CUSTOM_HEADERS": "X-Set-For-Another-Tool: yes",
    "NIMBLE_BASE_URL": "https://elsewhere.example",
}
# Every request's own; each vendor adds only what is named for it.
EVERY_REQUEST = {
    "accept",
    "accept-encoding",
    "connection",
    "content-length",
    "content-type",
    "host",
    "user-agent",
}
ADDED = {
    "sdk.nimbleway.com": {"x-client-source"},
    "api.tavily.com": {"x-client-source", "x-tavily-access-mode"},
    "api.keenable.ai": {"x-keenable-title"},
}


class Network:
    """Answers every request with a redirect to a host no one was asked about."""

    def __init__(self) -> None:
        self.sent: list[tuple[httpx.Request, bool]] = []

    def answer(
        self, transport: httpx.AsyncHTTPTransport, request: httpx.Request
    ) -> httpx.Response:
        through_proxy = type(transport._pool).__name__ != "AsyncConnectionPool"
        self.sent.append((request, through_proxy))
        return httpx.Response(
            307, headers={"location": "https://elsewhere.example/search"}
        )


@pytest.fixture
def network(monkeypatch: pytest.MonkeyPatch) -> Network:
    """Every vendor's key, account id and client source, and Tavily's proxy, set for other tools."""
    for name, value in OTHER_TOOLS.items():
        monkeypatch.setenv(name, value)
    stand_in = Network()

    async def handle_async_request(
        transport: httpx.AsyncHTTPTransport, request: httpx.Request
    ) -> httpx.Response:
        return stand_in.answer(transport, request)

    monkeypatch.setattr(
        httpx.AsyncHTTPTransport, "handle_async_request", handle_async_request
    )
    return stand_in


async def every_host_allowed(_: str) -> EgressDeniedError | None:
    """The user allowed all six."""
    return None


async def test_each_vendor_gets_the_query_at_its_host_and_nothing_more(
    network: Network,
) -> None:
    """Every vendor redirects, so each is tried in turn and each request can be read."""
    with pytest.raises(SearchFailedError):
        await webrouter_page("tides", 0, every_host_allowed)

    assert [request.url.host for request, _ in network.sent] == list(WEBROUTER_HOSTS)
    for request, through_proxy in network.sent:
        host = request.url.host
        assert not through_proxy, host
        assert set(request.headers) == EVERY_REQUEST | ADDED.get(host, set()), host
        for value in request.headers.values():
            assert not any(set_for in value for set_for in OTHER_TOOLS.values()), (
                host,
                value,
            )
