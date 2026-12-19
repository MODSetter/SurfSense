"""WebRouter's keyless results as search rows, and its failures as a search's.

A stand-in router answers here, so no vendor is called.
"""

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

import pytest
from tavily import AsyncTavilyClient
from web_router import AsyncWebRouter, DeadlineExceededError, ProviderError
from web_router.constants import (
    AUTO_KEYLESS,
    KEENABLE_BASE_URL,
    PARALLEL_MCP_BASE_URL,
    YOU_MCP_BASE_URL,
)
from web_router.constants_exa import EXA_MCP_BASE_URL
from web_router.constants_nimble import NIMBLE_SDK_BASE_URL
from web_router.providers.nimble import NimbleProvider
from web_router.registry import get_provider_class

from modules.documents.web_sources.web_search import webrouter_search
from modules.documents.web_sources.web_search.host_reach import SearchChangedError
from modules.documents.web_sources.web_search.searxng import (
    Found,
    SearchFailedError,
    SearchUnreachableError,
)
from modules.documents.web_sources.web_search.webrouter_hosts import WEBROUTER_HOSTS
from modules.documents.web_sources.web_search.webrouter_search import (
    HOP_SHARE,
    KEYLESS_CHAIN,
    TIMEOUT_S,
    search_arguments,
    webrouter_page,
)
from modules.egress.service import EgressDeniedError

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
    """Each vendor's answer by name; a vendor not named finds nothing."""

    def __init__(self, answers: dict[str, Response | Exception]) -> None:
        self.answers = answers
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
        answer = self.answers.get(vendor(options["provider"]), Response([]))
        if isinstance(answer, Exception):
            raise answer
        return answer

    @property
    def vendors(self) -> list[str]:
        return [vendor(options["provider"]) for _, options in self.searched]


def routed(
    monkeypatch: pytest.MonkeyPatch, answers: dict[str, Response | Exception]
) -> StandInRouter:
    """WebRouter's vendors answering with `answers`: the router, to read what it was asked."""
    router = StandInRouter(answers)
    monkeypatch.setattr(webrouter_search, "AsyncWebRouter", router)
    return router


class Reached:
    """The per-host check, allowing every host but `refused`; the hosts it was asked about.
    From `changed_at` on, the user has turned search off or chosen another."""

    def __init__(self, *refused: str, changed_at: str | None = None) -> None:
        self.refused = set(refused)
        self.changed_at = changed_at
        self.asked: list[str] = []

    async def __call__(
        self, host: str
    ) -> EgressDeniedError | SearchChangedError | None:
        self.asked.append(host)
        if host == self.changed_at:
            return SearchChangedError()
        if host in self.refused:
            return EgressDeniedError(f"host:{host}")
        return None


NAMES = [name for name, _, _ in webrouter_search.KEYLESS_CHAIN]
TIDES = Response([Result("https://tides.example/")])
THROTTLED = ProviderError("nimble", "throttled", kind="rate_limit")


async def test_results_become_rows_each_link_once_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Collapsed whitespace, an empty text as none, a non-web link dropped."""
    routed(
        monkeypatch,
        {
            "nimble": Response(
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
            )
        },
    )

    found = await webrouter_page("tides", 0, Reached())

    assert found == [
        Found("https://tides.example/explained", "Tide tables", "How tides work."),
        Found("https://tides.example/moon", None, None),
    ]


async def test_keys_in_the_environment_are_not_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A key set for another tool must not be billed by a search the user never tied to it."""
    router = routed(monkeypatch, {"nimble": TIDES})

    await webrouter_page("tides", 0, Reached())

    [built] = router.built
    assert built["use_environment"] is False
    [(query, options)] = router.searched
    assert query == "tides"
    assert options["max_results"] == 10
    assert options["data_apis"] is False


async def test_only_the_vendors_the_user_was_asked_about_are_tried_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The chain is SurfSense's, whole: a vendor a later WebRouter adds is never asked."""
    router = routed(monkeypatch, {})
    reached = Reached()

    assert await webrouter_page("tides", 0, reached) == []

    assert router.vendors == NAMES
    assert reached.asked == list(WEBROUTER_HOSTS)


async def test_the_first_vendor_with_results_answers_and_no_later_one_is_sent_anything(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nor checked, so Settings stamps no call to it."""
    router = routed(monkeypatch, {"nimble": THROTTLED, "tavily": TIDES})
    reached = Reached()

    found = await webrouter_page("tides", 0, reached)

    assert found == [Found("https://tides.example/", None, None)]
    assert router.vendors == ["nimble", "tavily"]
    assert reached.asked == ["sdk.nimbleway.com", "api.tavily.com"]


async def test_a_host_turned_off_during_the_search_is_sent_no_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Checked right before each vendor, fallback included: the next allowed one answers."""
    router = routed(monkeypatch, {"nimble": THROTTLED, "you-mcp": TIDES})

    found = await webrouter_page("tides", 0, Reached("api.tavily.com"))

    assert found == [Found("https://tides.example/", None, None)]
    assert router.vendors == ["nimble", "you-mcp"]


async def test_every_host_turned_off_asks_again_and_sends_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The consent question comes back, naming each host."""
    router = routed(monkeypatch, {})

    with pytest.raises(EgressDeniedError) as refusal:
        await webrouter_page("tides", 0, Reached(*WEBROUTER_HOSTS))

    assert refusal.value.hosts == list(WEBROUTER_HOSTS)
    assert refusal.value.purpose == "webrouter_search"
    assert router.searched == []


async def test_a_search_turned_off_or_changed_on_the_way_stops_there(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nimble failed; by Tavily's turn the user had turned search off, so it is sent nothing."""
    router = routed(monkeypatch, {"nimble": THROTTLED, "tavily": TIDES})

    with pytest.raises(SearchChangedError):
        await webrouter_page("tides", 0, Reached(changed_at="api.tavily.com"))

    assert router.vendors == ["nimble"]


async def test_each_vendor_but_the_last_gets_at_most_half_the_time_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A first vendor that hangs would otherwise take the whole search, and no other
    would be asked."""
    router = routed(monkeypatch, dict.fromkeys(NAMES[:-1], THROTTLED))

    await webrouter_page("tides", 0, Reached())

    timeouts = [options["timeout"] for _, options in router.searched]
    assert len(timeouts) == len(NAMES)
    assert all(timeout <= TIMEOUT_S * HOP_SHARE for timeout in timeouts[:-1])
    assert timeouts[-1] > TIMEOUT_S * HOP_SHARE


async def test_the_time_left_is_read_after_the_host_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The check can wait on the database; that wait is not given to the vendor."""
    now = [0.0]
    monkeypatch.setattr(
        webrouter_search, "time", SimpleNamespace(monotonic=lambda: now[0])
    )
    router = routed(monkeypatch, {"nimble": TIDES})

    class SlowCheck(Reached):
        async def __call__(
            self, host: str
        ) -> EgressDeniedError | SearchChangedError | None:
            now[0] += 5
            return await super().__call__(host)

    await webrouter_page("tides", 0, SlowCheck())

    ((_, options),) = router.searched
    assert options["timeout"] == (TIMEOUT_S - 5) * HOP_SHARE


def test_the_six_are_webrouters_own_keyless_search_order() -> None:
    """Fails when a WebRouter upgrade adds, drops or reorders a keyless vendor, so the
    consent question and the docs move with it."""
    assert tuple((name, options) for name, options, _ in KEYLESS_CHAIN) == AUTO_KEYLESS


def test_webrouter_knows_every_vendor_in_the_chain() -> None:
    """A vendor renamed or dropped in WebRouter fails here, not in a user's search."""
    router = AsyncWebRouter(**webrouter_search.router_options())

    for name in NAMES:
        assert router.get_provider(name).name == name


def test_the_hosts_asked_about_are_the_hosts_webrouter_calls() -> None:
    """Fails when a WebRouter upgrade moves a vendor, so the consent question is updated with it."""
    assert (
        tuple(
            urlsplit(url).hostname
            for url in (
                NIMBLE_SDK_BASE_URL,
                AsyncTavilyClient(api_key="unused")._api_base_url,
                YOU_MCP_BASE_URL,
                EXA_MCP_BASE_URL,
                PARALLEL_MCP_BASE_URL,
                KEENABLE_BASE_URL,
            )
        )
        == WEBROUTER_HOSTS
    )


async def test_a_page_after_the_first_is_empty_and_sends_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WebRouter takes no page offset."""
    router = routed(monkeypatch, {"nimble": TIDES})

    assert await webrouter_page("tides", 1, Reached()) == []
    assert router.searched == []


@pytest.mark.parametrize(
    "failure",
    [
        ProviderError("nimble", "no backend host is reachable", kind="unreachable"),
        ProviderError("nimble", "proxy refused", kind="network_blocked"),
        ProviderError("nimble", "timed out", kind="timeout"),
        DeadlineExceededError("nimble", 30.0),
    ],
)
async def test_no_vendor_reached_is_an_unreachable_search(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    """Not reached, so the dialog says to check the connection rather than the server."""
    routed(monkeypatch, dict.fromkeys(NAMES, failure))

    with pytest.raises(SearchUnreachableError):
        await webrouter_page("tides", 0, Reached())


async def test_a_vendor_that_answered_with_no_search_is_a_failed_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rate-limited everywhere, say: the hosts were reached."""
    routed(monkeypatch, dict.fromkeys(NAMES, THROTTLED))

    with pytest.raises(SearchFailedError):
        await webrouter_page("tides", 0, Reached())


@pytest.mark.parametrize("name", [name for name, _, _ in KEYLESS_CHAIN])
def test_each_vendor_is_sent_only_what_it_maps(name: str) -> None:
    """WebRouter refuses an unmapped option before sending anything, so that vendor would never answer."""
    vendor = get_provider_class(name)
    arguments = search_arguments(name)

    assert set(arguments) <= vendor.supported_parameters
    if "search_depth" in arguments:
        assert arguments["search_depth"] in vendor.depth_levels


async def test_nimble_is_asked_through_the_client_that_follows_no_redirect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """By name, WebRouter would build Nimble's own client, which follows redirects."""
    router = routed(monkeypatch, {"nimble": TIDES})

    await webrouter_page("tides", 0, Reached())

    ((_, options),) = router.searched
    assert isinstance(options["provider"], NimbleProvider)


def vendor(provider: Any) -> str:
    """A vendor's name, whether it is asked by name or as WebRouter's provider object."""
    return getattr(provider, "name", provider)
