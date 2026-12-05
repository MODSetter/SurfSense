import asyncio
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import SessionDep, transact
from api.notify import notify_document_updates
from modules.documents.schemas import DocumentRead
from modules.documents.web_sources.background_pull.pending_sources import (
    pending_sources,
    sources_of_links,
)
from modules.documents.web_sources.background_pull.pull_task import pull_web_source
from modules.documents.web_sources.link_consent import (
    refused_link_hosts,
    refused_search_host,
)
from modules.documents.web_sources.links import routed
from modules.documents.web_sources.rows.result_rows import result_row
from modules.documents.web_sources.schemas import (
    WebLinkDuplicate,
    WebLinksAdd,
    WebLinksOpen,
    WebLinksOutcome,
    WebResults,
    WebSearch,
)
from modules.documents.web_sources.web_search.search_rows import search_rows
from modules.documents.web_sources.web_search.search_server import search_server
from modules.documents.web_sources.web_search.searxng import (
    SearchFailedError,
    SearchUnreachableError,
)
from modules.documents.web_sources.youtube_reading.playlist import (
    PlaylistReadError,
    playlist_id,
    read_playlist,
)
from modules.documents.web_sources.youtube_reading.video_links import YOUTUBE_HOST
from modules.egress.last_calls import record_last_call
from modules.egress.service import EgressDeniedError, host_destination
from modules.embedding.dependencies import EMBEDDER_CHOSEN
from modules.events.dependencies import EventBrokerDep
from modules.workspaces.dependencies import WorkspaceDep

router = APIRouter(
    prefix="/workspaces/{workspace_id}/documents/web", tags=["documents"]
)


@router.post(
    "/search",
    response_model=WebResults,
    summary="Search the web, or YouTube, for links to add to Sources",
)
async def search_web(
    payload: WebSearch, workspace: WorkspaceDep, session: SessionDep
) -> WebResults:
    """POST, so the app asks the network question: a search is the user's own action."""

    def allowed_server(s: Session) -> tuple[str | None, EgressDeniedError | None]:
        server = search_server(s)
        if server is None:
            return None, None
        refusal = refused_search_host(s, server)
        if refusal is None and (destination := host_destination(server)):
            record_last_call(s, destination)
        return server, refusal

    # Committed before raising, so a refused host stays listed in Settings > Network.
    server, refusal = await transact(session, allowed_server)
    if refusal is not None:
        raise refusal
    if server is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": SEARCH_SERVER_NONE,
                "message": "Web search is off until a SearXNG server is added in "
                "Settings > Network.",
            },
        )
    try:
        return await search_rows(server, payload.query, payload.source, payload.page)
    except SearchUnreachableError as error:
        raise _search_refusal("search_unreachable", server) from error
    except SearchFailedError as error:
        raise _search_refusal("search_failed", server) from error


# No server is named, so nothing was sent; links pasted in still open.
SEARCH_SERVER_NONE = "search_server_none"
# The dialog words each `code` itself, naming the server's host.
_SEARCH_REFUSALS = {
    "search_unreachable": "the search server could not be reached",
    "search_failed": "the search server answered without searching",
}


def _search_refusal(code: str, server: str) -> HTTPException:
    return HTTPException(
        status.HTTP_502_BAD_GATEWAY,
        {
            "code": code,
            "host": urlsplit(server).hostname,
            "message": _SEARCH_REFUSALS[code],
        },
    )


@router.post(
    "/open",
    response_model=WebResults,
    summary="Pasted links as rows to add",
)
async def open_web_links(
    payload: WebLinksOpen, workspace: WorkspaceDep, session: SessionDep
) -> WebResults:
    """Links are local rows, except a playlist is expanded from YouTube."""
    urls = list(dict.fromkeys(payload.urls))
    playlist_urls = [url for url in urls if playlist_id(url) is not None]
    if playlist_urls:
        def allowed(s: Session) -> EgressDeniedError | None:
            refusal = refused_link_hosts(s, playlist_urls)
            if refusal is None and (destination := host_destination(f"https://{YOUTUBE_HOST}/")):
                record_last_call(s, destination)
            return refusal

        refusal = await transact(session, allowed)
        if refusal is not None:
            raise refusal
    results = [result_row(url, None, None) for url in urls if playlist_id(url) is None]
    seen = {result.url for result in results}
    more = False
    for url in playlist_urls:
        try:
            def reach(host: str) -> None:
                # Ensure the consent check covers every host playlist reads reach,
                # including www.youtube.com on continuation requests.
                nonlocal refusal
                refused = refused_link_hosts(session, [f"https://{host}/"])
                if refused is not None:
                    refusal = refused
                    raise refused

            videos, playlist_more = await asyncio.to_thread(
                read_playlist, url, page=payload.page, reach=reach
            )
            more = more or playlist_more
        except PlaylistReadError as error:
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY,
                {
                    "code": "youtube_playlist_unreadable",
                    "host": YOUTUBE_HOST,
                    "message": "the YouTube playlist could not be read",
                },
            ) from error
        for video in videos:
            if video.url not in seen:
                results.append(result_row(video.url, video.title, None))
                seen.add(video.url)
    return WebResults(results=results, more=more)


@router.post(
    "",
    response_model=WebLinksOutcome,
    dependencies=[EMBEDDER_CHOSEN],
    status_code=status.HTTP_201_CREATED,
    summary="Add links from the web to Sources",
)
async def add_web_links(
    payload: WebLinksAdd,
    workspace: WorkspaceDep,
    session: SessionDep,
    broker: EventBrokerDep,
) -> WebLinksOutcome:
    """Answers at once: each link is a pending source, pulled on the plugins queue."""
    urls = list(dict.fromkeys(payload.urls))
    known = await transact(session, sources_of_links, workspace.id, urls)
    links = [(url, routed(url)) for url in urls if url not in known]

    def written(s: Session) -> tuple[list, EgressDeniedError | None]:
        # Every host the reads start on, asked about before anything is written.
        refusal = refused_link_hosts(s, [url for url, _ in links])
        if refusal is not None:
            return [], refusal
        return pending_sources(s, workspace.id, links), None

    notes, refusal = await transact(session, written) if links else ([], None)
    if refusal is not None:
        raise refusal
    for note in notes:
        pull_web_source(note.id)
        notify_document_updates(broker, note)
    return WebLinksOutcome(
        created=[DocumentRead.model_validate(note) for note in notes],
        duplicates=[
            WebLinkDuplicate(url=url, document_id=known[url])
            for url in urls
            if url in known
        ],
    )
