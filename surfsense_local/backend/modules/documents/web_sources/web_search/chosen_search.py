"""The search the user chose: their SearXNG server when they named one, else WebRouter when
they turned it on, else none. A named server wins, so turning WebRouter on changes nothing
for someone who already hosts SearXNG."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from modules.documents.web_sources.link_consent import WEB_SEARCH, WEBROUTER_SEARCH
from modules.documents.web_sources.web_search.host_reach import Reach
from modules.documents.web_sources.web_search.search_server import (
    search_server,
    webrouter_on,
)
from modules.documents.web_sources.web_search.searxng import Found, searxng_page
from modules.documents.web_sources.web_search.webrouter_search import (
    WEBROUTER_HOSTS,
    webrouter_page,
)

# Pages a search shows at most, Show more asking for each.
MAX_PAGES = 5
# What a failure names in place of a server's host.
WEBROUTER = "WebRouter"


@dataclass(frozen=True)
class ChosenSearch:
    # What the dialog and the agent name when the search fails.
    name: str
    # Every host one search may reach, asked about in one question (ADR 0060).
    hosts: list[str]
    pages: int
    # The consent question its hosts are asked with.
    purpose: str
    # Takes the query, the page from 0, and the check each host passes just before it is sent anything.
    page: Callable[[str, int, Reach], Awaitable[list[Found]]]


def chosen_search(session: Session) -> ChosenSearch | None:
    """None while search is off: nothing is sent anywhere."""
    if (server := search_server(session)) is not None:
        host = urlsplit(server).hostname or server
        return ChosenSearch(
            host, [host], MAX_PAGES, WEB_SEARCH, partial(_searxng, server, host)
        )
    if webrouter_on(session):
        return ChosenSearch(
            WEBROUTER, list(WEBROUTER_HOSTS), 1, WEBROUTER_SEARCH, webrouter_page
        )
    return None


def search_purpose(hosts: list[str]) -> str:
    """The question for a search's refused hosts, when only the hosts are known."""
    return WEBROUTER_SEARCH if set(hosts) <= set(WEBROUTER_HOSTS) else WEB_SEARCH


async def _searxng(
    server: str, host: str, query: str, page: int, reach: Reach
) -> list[Found]:
    if (refusal := await reach(host)) is not None:
        raise refusal
    return await searxng_page(server, query, page)
