"""A search host, checked in Settings > Network just before it is sent the query and stamped
as called only then: the user may turn a host off while one before it is still answering,
and Settings shows no call that was not made."""

from collections.abc import Awaitable, Callable

from sqlalchemy.orm import Session

from modules.documents.web_sources.link_consent import refused_search_hosts
from modules.egress.last_calls import record_last_call
from modules.egress.service import EgressDeniedError, host_destination

# Asked with a host right before the search sends it anything; a refusal means send nothing.
Reach = Callable[[str], Awaitable[EgressDeniedError | None]]


def reach_host(session: Session, host: str) -> EgressDeniedError | None:
    """The caller commits, so a refused host stays listed and a call stays stamped."""
    refusal = refused_search_hosts(session, [host])
    if refusal is None and (destination := host_destination(f"https://{host}")):
        record_last_call(session, destination)
    return refusal
