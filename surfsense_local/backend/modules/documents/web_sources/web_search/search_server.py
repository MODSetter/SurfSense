"""Which SearXNG server a search asks, and whether WebRouter answers when none is named: the
user's choice. There is no default (ADR 0092), so search is off until the user names a
server or turns WebRouter on; reading a link they give needs neither."""

from sqlalchemy.orm import Session

from modules.documents.web_sources.web_search.models import WebSearchSettings

# The table's one row; the database refuses any other id.
SETTINGS_ROW = 1


def search_server(session: Session) -> str | None:
    """None while the user has named no server: no search is sent anywhere."""
    settings = session.get(WebSearchSettings, SETTINGS_ROW)
    return settings.searxng_url if settings is not None else None


def choose_search_server(session: Session, url: str | None) -> None:
    """None removes the server; WebRouter still answers if it is on."""
    settings = session.get(WebSearchSettings, SETTINGS_ROW)
    if settings is None:
        settings = WebSearchSettings(id=SETTINGS_ROW)
        session.add(settings)
    settings.searxng_url = url
    session.flush()


def webrouter_on(session: Session) -> bool:
    settings = session.get(WebSearchSettings, SETTINGS_ROW)
    return settings is not None and settings.webrouter


def choose_webrouter(session: Session, on: bool) -> None:
    settings = session.get(WebSearchSettings, SETTINGS_ROW)
    if settings is None:
        settings = WebSearchSettings(id=SETTINGS_ROW)
        session.add(settings)
    settings.webrouter = on
    session.flush()


def turn_search_off(session: Session) -> None:
    """No server and no WebRouter: nothing is sent anywhere."""
    choose_search_server(session, None)
    choose_webrouter(session, False)
