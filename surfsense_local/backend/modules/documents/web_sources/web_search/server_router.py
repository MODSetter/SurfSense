from fastapi import APIRouter

from api.dependencies import SessionDep
from modules.documents.web_sources.web_search.search_server import (
    choose_search_server,
    choose_webrouter,
    search_server,
    turn_search_off,
    webrouter_on,
)
from modules.documents.web_sources.web_search.server_schemas import (
    SearchServerRead,
    SearchServerUpdate,
    WebRouterUpdate,
)

router = APIRouter(prefix="/web-search", tags=["documents"])


@router.get(
    "/server",
    response_model=SearchServerRead,
    summary="The SearXNG server Add from the web searches with",
)
def read_search_server(session: SessionDep) -> SearchServerRead:
    return SearchServerRead(url=search_server(session), webrouter=webrouter_on(session))


@router.put(
    "/server",
    response_model=SearchServerRead,
    summary="Search with a SearXNG server, or stop using one",
)
def update_search_server(
    payload: SearchServerUpdate, session: SessionDep
) -> SearchServerRead:
    """Contacts nothing: the first search asks about the new server's host."""
    choose_search_server(session, payload.url)
    session.commit()
    return read_search_server(session)


@router.put(
    "/webrouter",
    response_model=SearchServerRead,
    summary="Search with WebRouter while no SearXNG server is named, or stop",
)
def update_webrouter(payload: WebRouterUpdate, session: SessionDep) -> SearchServerRead:
    """Contacts nothing: the first search asks about WebRouter's hosts."""
    choose_webrouter(session, payload.on)
    session.commit()
    return read_search_server(session)


@router.post(
    "/off",
    response_model=SearchServerRead,
    summary="Turn search off: no SearXNG server and no WebRouter",
)
def stop_searching(session: SessionDep) -> SearchServerRead:
    turn_search_off(session)
    session.commit()
    return read_search_server(session)
