"""A search host, checked just before it is sent the query and stamped as called only then:
the user may turn a host off in Settings > Network, or turn search off or choose another,
while one before it is still answering, and Settings shows no call that was not made."""

from collections.abc import Awaitable, Callable

from sqlalchemy.orm import Session

from modules.documents.web_sources.link_consent import (
    WEB_SEARCH,
    WEBROUTER_SEARCH,
    refused_search_hosts,
)
from modules.documents.web_sources.web_search.search_server import (
    search_server,
    webrouter_on,
)
from modules.egress.last_calls import record_last_call
from modules.egress.service import EgressDeniedError, host_destination


class SearchChangedError(Exception):
    """The user turned search off, or chose another, while this one ran: nothing more is
    sent, and the caller answers as a search started now would."""


# Asked with a host right before the search sends it anything; a refusal means send nothing,
# and a changed search means stop.
Reach = Callable[[str], Awaitable[EgressDeniedError | SearchChangedError | None]]


def reach_host(
    session: Session, host: str, purpose: str
) -> EgressDeniedError | SearchChangedError | None:
    """`purpose` is the running search's. Returned rather than raised: the caller commits,
    so a refused host stays listed, a call stays stamped, and no transaction is left open."""
    if _chosen_purpose(session) != purpose:
        return SearchChangedError()
    refusal = refused_search_hosts(session, [host])
    if refusal is None and (destination := host_destination(f"https://{host}")):
        record_last_call(session, destination)
    return refusal


def _chosen_purpose(session: Session) -> str | None:
    """As chosen_search picks: a named server wins, then WebRouter, else search is off."""
    if search_server(session) is not None:
        return WEB_SEARCH
    if webrouter_on(session):
        return WEBROUTER_SEARCH
    return None
