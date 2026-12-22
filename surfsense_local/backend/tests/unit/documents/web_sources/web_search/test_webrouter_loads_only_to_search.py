"""Every install starts the API, and most never turn WebRouter on: it is loaded, and its
data files read, only by a search that uses it."""

import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

from modules.documents.web_sources.web_search import chosen_search

pytestmark = pytest.mark.unit


def test_the_api_starts_without_loading_webrouter() -> None:
    """In a fresh interpreter: this test run has imported WebRouter already."""
    loaded = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, api.main; print('web_router' in sys.modules)",
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    assert loaded.stdout.strip() == "False"


async def test_the_first_search_loads_webrouter_off_the_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Other requests keep being served while it loads."""
    loaded_on: list[int] = []

    async def page(*_: object) -> list[object]:
        return []

    def import_module(name: str) -> SimpleNamespace:
        loaded_on.append(threading.get_ident())
        return SimpleNamespace(webrouter_page=page)

    monkeypatch.setattr(
        chosen_search, "importlib", SimpleNamespace(import_module=import_module)
    )

    await chosen_search.webrouter_page("tides", 0, None)  # type: ignore[arg-type]

    assert loaded_on and loaded_on[0] != threading.get_ident()
