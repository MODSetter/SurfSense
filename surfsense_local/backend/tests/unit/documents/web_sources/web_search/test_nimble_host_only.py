"""Nimble is sent a query only at its own host, with no key, even when it redirects.

Nimble's transport is stood in for, so nothing leaves the machine.
"""

import httpx
import pytest
from web_router import AsyncWebRouter, ProviderError

from modules.documents.web_sources.web_search.nimble_host_only import (
    NIMBLE_HOST,
    nimble_on_its_host,
)
from modules.documents.web_sources.web_search.webrouter_search import KEYLESS_CHAIN

pytestmark = pytest.mark.unit


class Nimble:
    """Nimble's network: `answer` for its host, and every request it was sent."""

    def __init__(self, answer: httpx.Response) -> None:
        self.answer = answer
        self.sent: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        if request.url.host != NIMBLE_HOST:
            return httpx.Response(200, json={"results": []})
        return self.answer


async def search(nimble: Nimble) -> list[str]:
    """The links one search through Nimble finds, Nimble's network being `nimble`."""
    async with (
        AsyncWebRouter(use_environment=False) as router,
        nimble_on_its_host(httpx.MockTransport(nimble)) as provider,
    ):
        response = await router.search(
            "tides", provider=provider, max_results=10, data_apis=False
        )
    return [result.url for result in response.results]


def test_the_host_is_the_one_the_user_is_asked_about() -> None:
    """The consent question names this host; no other is ever sent the query."""
    asked = {name: host for name, _, host in KEYLESS_CHAIN}

    assert asked["nimble"] == NIMBLE_HOST


async def test_a_redirect_to_another_host_is_never_followed() -> None:
    """The SDK follows redirects with the query in the body; that host was never asked about."""
    nimble = Nimble(
        httpx.Response(307, headers={"location": "https://elsewhere.example/search"})
    )

    with pytest.raises(ProviderError):
        await search(nimble)

    assert [request.url.host for request in nimble.sent] == [NIMBLE_HOST]


async def test_nimbles_own_answer_arrives_without_a_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A key the user set for another tool is never sent."""
    monkeypatch.setenv("NIMBLE_API_KEY", "set-for-another-tool")
    nimble = Nimble(
        httpx.Response(200, json={"results": [{"url": "https://tides.example/"}]})
    )

    found = await search(nimble)

    assert found == ["https://tides.example/"]
    assert [request.url.host for request in nimble.sent] == [NIMBLE_HOST]
    assert "authorization" not in nimble.sent[0].headers
