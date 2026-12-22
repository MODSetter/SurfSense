"""A frozen build carries what a search through WebRouter loads by name or reads by path."""

import sys
from pathlib import Path, PurePath

import pytest
from web_router.registry import _BUILTIN_PROVIDERS

from modules.documents.web_sources.web_search import chosen_search
from modules.documents.web_sources.web_search.webrouter_search import KEYLESS_CHAIN

pytestmark = pytest.mark.unit

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "bundling"))
from webrouter_inputs import webrouter_inputs  # noqa: E402


def test_every_vendor_a_search_tries_ships() -> None:
    """WebRouter imports a vendor's module on first use, which the analyser cannot follow."""
    _, hiddenimports = webrouter_inputs()

    tried = {_BUILTIN_PROVIDERS[name][0] for name, _, _ in KEYLESS_CHAIN}

    assert tried == set(hiddenimports) - {chosen_search._WEBROUTER_SEARCH}


def test_the_search_module_loaded_by_name_ships() -> None:
    """chosen_search imports the search with import_module, which the analyser cannot follow."""
    _, hiddenimports = webrouter_inputs()

    assert chosen_search._WEBROUTER_SEARCH in hiddenimports


def test_the_files_a_search_reads_ship_and_the_vendor_catalog_does_not() -> None:
    """A router reads its chains and prices by path; the 6.5 MB catalog is never opened."""
    datas, _ = webrouter_inputs()

    shipped = {Path(source).name for source, _ in datas}

    assert shipped == {"chains.json", "prices.json"}
    # PyInstaller writes the destination with the platform's separator.
    assert {PurePath(destination).parts for _, destination in datas} == {
        ("web_router", "data")
    }
