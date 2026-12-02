"""One page of web results from WebRouter's public keyless tiers, for users who host no SearXNG.

Keys in the environment are ignored: a key the user set for another tool must not be
billed by a search they never tied to it.
"""

from web_router import (
    AsyncWebRouter,
    DeadlineExceededError,
    ProviderError,
    WebRouterError,
)

from modules.documents.web_sources.web_search.searxng import (
    Found,
    SearchFailedError,
    SearchUnreachableError,
)

# The keyless tiers' hosts, in the order WebRouter tries them: one is asked only
# when those before it are rate-limited or down, so consent covers them all up front.
WEBROUTER_HOSTS = (
    "sdk.nimbleway.com",
    "api.tavily.com",
    "api.you.com",
    "mcp.exa.ai",
    "search.parallel.ai",
    "api.keenable.ai",
)
# Up to ten results, one page: WebRouter's search takes a count but no page offset.
RESULTS = 10
# As long as a SearXNG server is given; the tier answered in 2 to 9 seconds when measured.
TIMEOUT_S = 30.0
_NOT_REACHED = frozenset({"unreachable", "network_blocked", "timeout"})


async def webrouter_page(query: str, page: int) -> list[Found]:
    """`page` counts from 0; every page after the first is empty."""
    if page > 0:
        return []
    try:
        async with AsyncWebRouter(use_environment=False) as router:
            response = await router.search(
                query,
                max_results=RESULTS,
                search_depth="lite",
                timeout=TIMEOUT_S,
                data_apis=False,
            )
    except DeadlineExceededError as error:
        raise SearchUnreachableError(str(error)) from error
    except ProviderError as error:
        if error.kind in _NOT_REACHED:
            raise SearchUnreachableError(str(error)) from error
        raise SearchFailedError(str(error)) from error
    except WebRouterError as error:
        raise SearchFailedError(str(error)) from error
    return _found(response.results)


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
