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

# The keyless vendors WebRouter may try, in order, each with the host it calls. Passed as
# WebRouter's whole chain, so a vendor a later WebRouter adds is never asked; one is tried
# only when those before it are rate-limited or down, so consent covers them all up front.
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
# As long as a SearXNG server is given; the tier answered in 2 to 9 seconds when measured.
TIMEOUT_S = 30.0
_NOT_REACHED = frozenset({"unreachable", "network_blocked", "timeout"})


def router_options() -> dict:
    """No key from the environment, and no vendor outside `KEYLESS_CHAIN`."""
    chain = [(name, dict(options)) for name, options, _ in KEYLESS_CHAIN]
    return {"use_environment": False, "provider_config": {"auto": {"chain": chain}}}


async def webrouter_page(query: str, page: int) -> list[Found]:
    """`page` counts from 0; every page after the first is empty."""
    if page > 0:
        return []
    try:
        async with AsyncWebRouter(**router_options()) as router:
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
