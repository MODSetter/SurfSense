"""The search the user chose: their SearXNG server when they named one, else WebRouter when
they turned it on, else none. A named server wins, so turning WebRouter on changes nothing
for someone who already hosts SearXNG."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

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
    page: Callable[[str, int], Awaitable[list[Found]]]


def chosen_search(session: Session) -> ChosenSearch | None:
    """None while search is off: nothing is sent anywhere."""
    if (server := search_server(session)) is not None:
        host = urlsplit(server).hostname or server
        return ChosenSearch(host, [host], MAX_PAGES, partial(searxng_page, server))
    if webrouter_on(session):
        return ChosenSearch(WEBROUTER, list(WEBROUTER_HOSTS), 1, webrouter_page)
    return None
