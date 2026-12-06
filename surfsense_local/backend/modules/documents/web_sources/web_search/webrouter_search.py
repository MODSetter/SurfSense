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
from modules.documents.web_sources.web_search.host_reach import Reach
from modules.documents.web_sources.web_search.nimble_host_only import (
    nimble_on_its_host,
)
from modules.documents.web_sources.web_search.searxng import (
    Found,
    SearchFailedError,
    SearchUnreachableError,
)
from modules.egress.service import HOST_PREFIX, EgressDeniedError

# The keyless vendors a search may try, in order, each with the host it calls. SurfSense
# walks them itself rather than through WebRouter's own fallback, so each host is checked
# right before it is sent the query, and a vendor a later WebRouter adds is never asked.
KEYLESS_CHAIN = (
    ("nimble", {"allow_keyless": True}, "sdk.nimbleway.com"),
    ("tavily", {"allow_keyless": True}, "api.tavily.com"),
    ("you-mcp", {}, "api.you.com"),
    ("exa-mcp", {}, "mcp.exa.ai"),
    ("parallel-mcp", {}, "search.parallel.ai"),
    ("keenable", {"allow_keyless": True}, "api.keenable.ai"),
)
WEBROUTER_HOSTS = tuple(host for _, _, host in KEYLESS_CHAIN)
# Up to ten results, one page: WebRouter's search takes a count but no page offset.
RESULTS = 10
# For the whole search, as long as a SearXNG server is given; one tier answered in 2 to 9 s.
TIMEOUT_S = 30.0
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
    ):
        for name, _, host in KEYLESS_CHAIN:
            left = deadline - time.monotonic()
            if left <= 0:
                failures.append(DeadlineExceededError(name, TIMEOUT_S))
                break
            if await reach(host) is not None:
                refused.append(host)
                continue
            try:
                response = await router.search(
                    query,
                    provider=nimble if name == "nimble" else name,
                    timeout=left,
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
