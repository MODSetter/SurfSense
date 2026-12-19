"""The search the user chose: their SearXNG server when they named one, else WebRouter when
they turned it on, else none. A named server wins, so turning WebRouter on changes nothing
for someone who already hosts SearXNG."""

import asyncio
import importlib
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
from modules.documents.web_sources.web_search.webrouter_hosts import WEBROUTER_HOSTS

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


async def _searxng(
    server: str, host: str, query: str, page: int, reach: Reach
) -> list[Found]:
    if (refusal := await reach(host)) is not None:
        raise refusal
    return await searxng_page(server, query, page)


_WEBROUTER_SEARCH = "modules.documents.web_sources.web_search.webrouter_search"


async def webrouter_page(query: str, page: int, reach: Reach) -> list[Found]:
    # Imported where a search runs: every install starts the API, and most never turn
    # WebRouter on, so it is not loaded, nor its data files read, until then. The first
    # import runs in a worker thread so the API's event loop keeps serving meanwhile.
    module = await asyncio.to_thread(importlib.import_module, _WEBROUTER_SEARCH)
    return await module.webrouter_page(query, page, reach)
