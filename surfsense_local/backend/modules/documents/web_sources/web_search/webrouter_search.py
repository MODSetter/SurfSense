"""One page of web results from WebRouter's public keyless tiers, for users who host no SearXNG.

Keys in the environment are ignored: a key the user set for another tool must not be
billed by a search they never tied to it.
"""

import time

from web_router import (
    AsyncWebRouter,
    DeadlineExceededError,
    ProviderError,
    WebRouterError,
)

from modules.documents.web_sources.link_consent import WEBROUTER_SEARCH
from modules.documents.web_sources.web_search.host_reach import (
    Reach,
    SearchChangedError,
)
from modules.documents.web_sources.web_search.nimble_host_only import (
    nimble_on_its_host,
)
from modules.documents.web_sources.web_search.searxng import (
    Found,
    SearchFailedError,
    SearchUnreachableError,
)
from modules.documents.web_sources.web_search.tavily_host_only import (
    tavily_on_its_host,
)
from modules.documents.web_sources.web_search.webrouter_hosts import (
    KEYLESS_CHAIN,
)
from modules.egress.service import HOST_PREFIX, EgressDeniedError

# Up to ten results, one page: WebRouter's search takes a count but no page offset.
RESULTS = 10
# For the whole search, as long as a SearXNG server is given; one tier answered in 2 to 9 s.
TIMEOUT_S = 30.0
# Each vendor but the last gets at most this share of the time left, so one that hangs
# leaves the rest time to answer, as WebRouter's own fallback does.
HOP_SHARE = 0.5
_NOT_REACHED = frozenset({"unreachable", "network_blocked", "timeout"})
# Parallel's MCP maps only a result count; WebRouter refuses it a depth before sending anything.
_NO_DEPTH = frozenset({"parallel-mcp"})


def search_arguments(name: str) -> dict:
    """What a vendor is asked for: ten results, the fastest depth where it has one."""
    if name in _NO_DEPTH:
        return {"max_results": RESULTS}
    return {"max_results": RESULTS, "search_depth": "lite"}


def router_options() -> dict:
    """No key from the environment; the vendors that need it may answer without one."""
    keyless = {name: dict(options) for name, options, _ in KEYLESS_CHAIN if options}
    return {"use_environment": False, "provider_config": keyless}


async def webrouter_page(query: str, page: int, reach: Reach) -> list[Found]:
    """`page` counts from 0; every page after the first is empty.

    The first vendor with results answers. One that fails or finds nothing hands on to the
    next, as WebRouter's own fallback does; when every vendor tried found nothing, that is
    the answer."""
    if page > 0:
        return []
    deadline = time.monotonic() + TIMEOUT_S
    refused: list[str] = []
    failures: list[WebRouterError] = []
    answered = False
    async with (
        AsyncWebRouter(**router_options()) as router,
        nimble_on_its_host() as nimble,
        tavily_on_its_host() as tavily,
    ):
        # Two SDKs WebRouter would build to follow redirects and send more than the
        # query; the other four it builds itself, with redirects pinned off.
        own_clients = {"nimble": nimble, "tavily": tavily}
        for number, (name, _, host) in enumerate(KEYLESS_CHAIN, start=1):
            if deadline - time.monotonic() <= 0:
                failures.append(DeadlineExceededError(name, TIMEOUT_S))
                break
            refusal = await reach(host)
            if isinstance(refusal, SearchChangedError):
                raise refusal
            if refusal is not None:
                refused.append(host)
                continue
            # Read after the host check, which can wait on the database.
            left = deadline - time.monotonic()
            if left <= 0:
                failures.append(DeadlineExceededError(name, TIMEOUT_S))
                break
            last = number == len(KEYLESS_CHAIN)
            try:
                response = await router.search(
                    query,
                    provider=own_clients.get(name, name),
                    timeout=left if last else left * HOP_SHARE,
                    data_apis=False,
                    **search_arguments(name),
                )
            except WebRouterError as error:
                failures.append(error)
                continue
            answered = True
            if found := _found(response.results):
                return found
    if answered:
        return []
    if failures:
        raise _failed(failures)
    # Every host was turned off after the search was allowed: ask again, as before a search.
    raise EgressDeniedError(
        f"{HOST_PREFIX}{refused[0]}", hosts=refused, purpose=WEBROUTER_SEARCH
    )


def _failed(failures: list[WebRouterError]) -> Exception:
    """Unreachable only when no vendor was reached; a vendor that answered without a search
    (rate-limited, say) makes it a failed search, as a server that refused would."""
    if all(_not_reached(error) for error in failures):
        return SearchUnreachableError(str(failures[-1]))
    return SearchFailedError(str(failures[-1]))


def _not_reached(error: WebRouterError) -> bool:
    if isinstance(error, DeadlineExceededError):
        return True
    return isinstance(error, ProviderError) and error.kind in _NOT_REACHED


def _found(results: list) -> list[Found]:
    """Web links only, each once, in WebRouter's order."""
    found: list[Found] = []
    seen: set[str] = set()
    for result in results:
        url = result.url
        if not url.startswith(("http://", "https://")) or url in seen:
            continue
        seen.add(url)
        found.append(Found(url, _text(result.title), _text(result.description)))
    return found


def _text(value: str | None) -> str | None:
    if not value:
        return None
    return " ".join(value.split()) or None
