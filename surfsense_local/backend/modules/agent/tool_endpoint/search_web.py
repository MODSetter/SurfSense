"""The web search tool: the results of the search the user chose, their SearXNG server or
WebRouter, as Add from the web searches; off while they chose neither."""

import asyncio
from typing import Any

from sqlalchemy.orm import Session

from modules.agent.tool_endpoint.tool import Tool, ToolCallError
from modules.agent.tool_endpoint.turn_scope import TurnScope
from modules.agent.tool_endpoint.web_reach import refused_text, require_hosts
from modules.documents.web_sources.web_search.chosen_search import (
    MAX_PAGES,
    chosen_search,
)
from modules.documents.web_sources.web_search.host_reach import (
    SearchChangedError,
    reach_host,
)
from modules.documents.web_sources.web_search.searxng import (
    SearchFailedError,
    SearchUnreachableError,
)
from modules.egress.service import EgressDeniedError

TOOL_NAME = "search_web"
SEARCH_OFF = (
    "Web search is off: the user has added no SearXNG server and not turned "
    "on WebRouter in Settings > Network. Answer without searching, or read a "
    "link the user gives with surfsense_read_web_page."
)
# As long as the dialog's box takes.
MAX_QUERY = 500

LISTING: dict[str, Any] = {
    "name": TOOL_NAME,
    "description": (
        "Search the web, for what the user's sources do "
        "not hold, such as recent facts. Returns each result's title, link and "
        "snippet. Read a result with surfsense_read_web_page, or a YouTube video's "
        "words with surfsense_read_youtube_transcript, before relying on it."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "What to search for, as typed into a search engine.",
            },
            "page": {
                "type": "integer",
                "description": f"The page of results, 1 to {MAX_PAGES}. Leave out for 1.",
            },
        },
        "required": ["query"],
    },
}


def _search(session: Session, scope: TurnScope, arguments: dict[str, Any]) -> str:
    query = str(arguments.get("query") or "").strip()[:MAX_QUERY]
    if not query:
        raise ToolCallError("Give a query to search for.")
    page = arguments.get("page")
    page = 1 if page is None else page
    if (
        not isinstance(page, int)
        or isinstance(page, bool)
        or not 1 <= page <= MAX_PAGES
    ):
        raise ToolCallError(f"page is a number from 1 to {MAX_PAGES}.")
    try:
        return _search_once(session, query, page)
    except SearchChangedError:
        # Turned off, or another chosen, while it ran: answer as a search started now would.
        try:
            return _search_once(session, query, page)
        except SearchChangedError as error:
            raise ToolCallError(SEARCH_OFF) from error


def _search_once(session: Session, query: str, page: int) -> str:
    search = chosen_search(session)
    if search is None:
        raise ToolCallError(SEARCH_OFF)
    # A page past the last contacts no one, so it asks nothing.
    if page > search.pages:
        return f"No more results for {query!r}."
    require_hosts(session, search.hosts, search.purpose, calling=False)

    def reach_now(host: str) -> EgressDeniedError | SearchChangedError | None:
        refusal = reach_host(session, host, search.purpose)
        session.commit()
        return refusal

    async def reach(host: str) -> EgressDeniedError | SearchChangedError | None:
        # Off the search's event loop, where no SQLite transaction may open.
        return await asyncio.to_thread(reach_now, host)

    try:
        found = asyncio.run(search.page(query, page - 1, reach))
    except EgressDeniedError as error:
        raise ToolCallError(refused_text(error.hosts, search.purpose)) from error
    except SearchUnreachableError as error:
        raise ToolCallError(
            f"The search at {search.name} could not be reached. Answer without the "
            "web, or try again later."
        ) from error
    except SearchFailedError as error:
        raise ToolCallError(
            f"The search at {search.name} answered without searching. Answer "
            "without the web, or try again later."
        ) from error
    if not found:
        return f"No results for {query!r}."
    lines = [f"Page {page} of the results for {query!r}:"]
    for number, result in enumerate(found, start=1):
        lines.append(f"{number}. {result.title or result.url}\n   {result.url}")
        if result.description:
            lines.append(f"   {result.description}")
    if page < search.pages:
        lines.append(f"Call surfsense_{TOOL_NAME} again with page {page + 1} for more.")
    return "\n".join(lines)


# It waits on the network, holding no transaction meanwhile.
SEARCH_WEB = Tool(listing=LISTING, run=_search, waits=True)
