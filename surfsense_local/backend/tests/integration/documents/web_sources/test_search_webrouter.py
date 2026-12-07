"""Search in Add from the web through WebRouter, for users who host no SearXNG server.

WebRouter's own page is stood in for, so no vendor is called.
"""

import pytest
from httpx import AsyncClient
from web_router import ProviderError

from modules.documents.web_sources.web_search import chosen_search
from modules.documents.web_sources.web_search.host_reach import Reach
from modules.documents.web_sources.web_search.searxng import (
    Found,
    SearchUnreachableError,
)
from modules.documents.web_sources.web_search.webrouter_hosts import WEBROUTER_HOSTS
from tests.integration.documents.web_sources.conftest import SearchServer, allow
from tests.integration.documents.web_sources.stand_in_site import (
    found,
    results,
    searxng,
)
from tests.integration.documents.web_sources.stand_in_webrouter import (
    Response,
    Result,
    last_calls,
    turn_off,
    vendors,
)
from tests.mcp_test_server import serving

pytestmark = pytest.mark.integration

SETTING = "/web-search/webrouter"


def search_url(workspace_id: int) -> str:
    """Where the dialog sends a search."""
    return f"/workspaces/{workspace_id}/documents/web/search"


@pytest.fixture
def webrouter_answers(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """WebRouter's page, standing in for the vendors; the searches it was asked."""
    asked: list[tuple[str, int]] = []

    async def page(query: str, number: int, reach: Reach) -> list[Found]:
        asked.append((query, number))
        return [
            Found("https://tides.example/explained", "Tide tables", "How tides work."),
            Found("https://youtu.be/dQw4w9WgXcQ", "Tides in a minute", None),
        ]

    monkeypatch.setattr(chosen_search, "webrouter_page", page)
    return asked


async def test_webrouter_is_off_until_the_user_turns_it_on(client: AsyncClient) -> None:
    """Opt-in: a fresh install searches nowhere, as before."""
    assert (await client.get("/web-search/server")).json()["webrouter"] is False

    turned_on = await client.put(SETTING, json={"on": True})

    assert turned_on.status_code == 200, turned_on.text
    assert turned_on.json() == {"url": None, "webrouter": True}
    turned_off = await client.put(SETTING, json={"on": False})
    assert turned_off.json() == {"url": None, "webrouter": False}


async def test_turned_on_its_hosts_are_asked_about_in_one_question(
    client: AsyncClient, workspace_id: int, webrouter_answers: list[tuple[str, int]]
) -> None:
    """Every host a search may reach, since one answers when those before it cannot."""
    await client.put(SETTING, json={"on": True})

    searched = await client.post(search_url(workspace_id), json={"query": "tides"})

    assert searched.status_code == 403
    detail = searched.json()["detail"]
    assert detail["code"] == "egress_disabled"
    assert detail["hosts"] == list(WEBROUTER_HOSTS)
    # Its own question: these are search services, not a SearXNG server.
    assert detail["purpose"] == "webrouter_search"
    assert webrouter_answers == []


async def test_once_allowed_a_search_shows_one_page_of_rows(
    client: AsyncClient, workspace_id: int, webrouter_answers: list[tuple[str, int]]
) -> None:
    """WebRouter takes no page offset, so there is no Show more."""
    await client.put(SETTING, json={"on": True})
    await allow(client, *WEBROUTER_HOSTS)

    searched = await client.post(search_url(workspace_id), json={"query": "tides"})

    assert searched.status_code == 200, searched.text
    assert searched.json() == {
        "results": [
            {
                "url": "https://tides.example/explained",
                "title": "Tide tables",
                "description": "How tides work.",
                "site": "tides.example",
                "puller": "web_page",
            },
            {
                "url": "https://youtu.be/dQw4w9WgXcQ",
                "title": "Tides in a minute",
                "description": None,
                "site": "youtu.be",
                "puller": "youtube",
            },
        ],
        "more": False,
    }
    assert webrouter_answers == [("tides", 0)]


async def test_a_named_searxng_server_wins_over_webrouter(
    client: AsyncClient,
    workspace_id: int,
    search_server: SearchServer,
    webrouter_answers: list[tuple[str, int]],
) -> None:
    """Turning WebRouter on changes nothing for someone who hosts SearXNG."""
    await client.put(SETTING, json={"on": True})
    search_server.answer(results(found("https://tides.example/own", "From our server")))

    searched = await client.post(search_url(workspace_id), json={"query": "tides"})

    assert searched.status_code == 200, searched.text
    assert [row["url"] for row in searched.json()["results"]] == [
        "https://tides.example/own"
    ]
    assert webrouter_answers == []


async def test_no_vendor_reached_names_webrouter(
    client: AsyncClient, workspace_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dialog names WebRouter where it would name a server's host."""

    async def page(query: str, number: int, reach: Reach) -> list[Found]:
        raise SearchUnreachableError("no backend host is reachable")

    monkeypatch.setattr(chosen_search, "webrouter_page", page)
    await client.put(SETTING, json={"on": True})
    await allow(client, *WEBROUTER_HOSTS)

    searched = await client.post(search_url(workspace_id), json={"query": "tides"})

    assert searched.status_code == 502
    assert searched.json()["detail"]["code"] == "search_unreachable"
    assert searched.json()["detail"]["host"] == "WebRouter"


async def test_a_vendor_turned_off_during_the_search_receives_no_query(
    client: AsyncClient, workspace_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tavily turned off while Nimble is still answering: when Nimble fails, the search
    skips Tavily and the next allowed vendor answers."""

    async def nimble_fails_after_tavily_is_turned_off() -> Exception:
        await turn_off(client, "api.tavily.com")
        return ProviderError("nimble", "throttled", kind="rate_limit")

    stand_in = vendors(
        monkeypatch,
        {
            "nimble": nimble_fails_after_tavily_is_turned_off,
            "tavily": Response([Result("https://tides.example/tavily")]),
            "you-mcp": Response([Result("https://tides.example/you")]),
        },
    )
    await client.put(SETTING, json={"on": True})
    await allow(client, *WEBROUTER_HOSTS)

    searched = await client.post(search_url(workspace_id), json={"query": "tides"})

    assert searched.status_code == 200, searched.text
    assert [row["url"] for row in searched.json()["results"]] == [
        "https://tides.example/you"
    ]
    assert stand_in.asked == ["nimble", "you-mcp"]


async def test_only_the_vendor_that_answered_is_stamped_as_called(
    client: AsyncClient, workspace_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nimble answers at once, so the other five show no new call in Settings."""
    vendors(monkeypatch, {"nimble": Response([Result("https://tides.example/")])})
    await client.put(SETTING, json={"on": True})
    await allow(client, *WEBROUTER_HOSTS)
    before = await last_calls(client)

    searched = await client.post(search_url(workspace_id), json={"query": "tides"})

    assert searched.status_code == 200, searched.text
    after = await last_calls(client)
    assert after["sdk.nimbleway.com"] is not None
    assert after["sdk.nimbleway.com"] != before["sdk.nimbleway.com"]
    for host in WEBROUTER_HOSTS[1:]:
        assert after[host] == before[host]


async def test_turning_search_off_during_the_search_stops_it(
    client: AsyncClient, workspace_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Turned off while Nimble is answering: when Nimble fails, no later vendor is sent
    the query, and the dialog says search is off."""

    async def nimble_fails_after_search_is_turned_off() -> Exception:
        off = await client.post("/web-search/off")
        assert off.status_code == 200, off.text
        return ProviderError("nimble", "throttled", kind="rate_limit")

    stand_in = vendors(
        monkeypatch,
        {
            "nimble": nimble_fails_after_search_is_turned_off,
            "tavily": Response([Result("https://tides.example/tavily")]),
        },
    )
    await client.put(SETTING, json={"on": True})
    await allow(client, *WEBROUTER_HOSTS)

    searched = await client.post(search_url(workspace_id), json={"query": "tides"})

    assert searched.status_code == 409, searched.text
    assert searched.json()["detail"]["code"] == "search_server_none"
    assert stand_in.asked == ["nimble"]


async def test_a_server_named_during_the_search_answers_in_its_place(
    client: AsyncClient, workspace_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server named while Nimble is answering wins, as it would have at the start: no
    later vendor is sent the query, and the server answers it."""
    asked: list = []
    answers = [results(found("https://tides.example/own", "From our server"))]

    with serving(searxng(lambda _: answers.pop(0), asked)) as base:

        async def nimble_fails_after_a_server_is_named() -> Exception:
            chosen = await client.put("/web-search/server", json={"url": base})
            assert chosen.status_code == 200, chosen.text
            return ProviderError("nimble", "throttled", kind="rate_limit")

        stand_in = vendors(
            monkeypatch,
            {
                "nimble": nimble_fails_after_a_server_is_named,
                "tavily": Response([Result("https://tides.example/tavily")]),
            },
        )
        await client.put(SETTING, json={"on": True})
        await allow(client, *WEBROUTER_HOSTS)

        searched = await client.post(search_url(workspace_id), json={"query": "tides"})

    assert searched.status_code == 200, searched.text
    assert [row["url"] for row in searched.json()["results"]] == [
        "https://tides.example/own"
    ]
    assert stand_in.asked == ["nimble"]
    assert len(asked) == 1
