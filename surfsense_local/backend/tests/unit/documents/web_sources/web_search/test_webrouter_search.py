"""WebRouter's keyless results as search rows, and its failures as a search's.

A stand-in router answers here, so no vendor is called.
"""

from dataclasses import dataclass
from typing import Any

import pytest
from web_router import DeadlineExceededError, ProviderError

from modules.documents.web_sources.web_search import webrouter_search
from modules.documents.web_sources.web_search.searxng import (
    Found,
    SearchFailedError,
    SearchUnreachableError,
)
from modules.documents.web_sources.web_search.webrouter_search import webrouter_page

pytestmark = pytest.mark.unit


@dataclass
class Result:
    url: str
    title: str | None = None
    description: str | None = None


@dataclass
class Response:
    results: list[Result]


class StandInRouter:
    def __init__(self, answer: Response | Exception) -> None:
        self.answer = answer
        self.built: list[dict[str, Any]] = []
        self.searched: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, **options: Any) -> "StandInRouter":
        self.built.append(options)
        return self

    async def __aenter__(self) -> "StandInRouter":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def search(self, query: str, **options: Any) -> Response:
        self.searched.append((query, options))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def routed(
    monkeypatch: pytest.MonkeyPatch, answer: Response | Exception
) -> StandInRouter:
    """WebRouter answering with `answer`: the router, to read what it was asked."""
    router = StandInRouter(answer)
    monkeypatch.setattr(webrouter_search, "AsyncWebRouter", router)
    return router


async def test_results_become_rows_each_link_once_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Collapsed whitespace, an empty text as none, a non-web link dropped."""
    routed(
        monkeypatch,
        Response(
            [
                Result(
                    "https://tides.example/explained",
                    "Tide  tables",
                    "How\ntides work.",
                ),
                Result("ftp://tides.example/table.txt", "A file server"),
                Result("https://tides.example/explained", "Tide tables again"),
                Result("https://tides.example/moon", "", "   "),
            ]
        ),
    )

    found = await webrouter_page("tides", 0)

    assert found == [
        Found("https://tides.example/explained", "Tide tables", "How tides work."),
        Found("https://tides.example/moon", None, None),
    ]


async def test_keys_in_the_environment_are_not_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A key set for another tool must not be billed by a search the user never tied to it."""
    router = routed(monkeypatch, Response([]))

    await webrouter_page("tides", 0)

    assert router.built == [{"use_environment": False}]
    [(query, options)] = router.searched
    assert query == "tides"
    assert options["max_results"] == 10
    assert options["data_apis"] is False


async def test_a_page_after_the_first_is_empty_and_sends_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WebRouter takes no page offset."""
    router = routed(monkeypatch, Response([Result("https://tides.example/")]))

    assert await webrouter_page("tides", 1) == []
    assert router.searched == []


@pytest.mark.parametrize(
    "failure",
    [
        ProviderError("auto", "no backend host is reachable", kind="unreachable"),
        ProviderError("auto", "proxy refused", kind="network_blocked"),
        ProviderError("nimble", "timed out", kind="timeout"),
        DeadlineExceededError("auto", 30.0),
    ],
)
async def test_no_backend_reached_is_an_unreachable_search(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    """Not reached, so the dialog says to check the connection rather than the server."""
    routed(monkeypatch, failure)

    with pytest.raises(SearchUnreachableError):
        await webrouter_page("tides", 0)


async def test_a_backend_that_answered_with_no_search_is_a_failed_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rate-limited everywhere, say: the hosts were reached."""
    routed(
        monkeypatch, ProviderError("auto", "every backend throttled", kind="rate_limit")
    )

    with pytest.raises(SearchFailedError):
        await webrouter_page("tides", 0)
