"""What a search through WebRouter loads that PyInstaller's analyser cannot follow."""

from PyInstaller.utils.hooks import collect_data_files

# WebRouter imports a vendor's module by name the first time it is asked, so none of
# them is analysed. These are the six a search tries (webrouter_search.KEYLESS_CHAIN);
# a test fails when the two lists differ.
_VENDOR_MODULES = [
    "web_router.providers.nimble",
    "web_router.providers.tavily",
    "web_router.providers.you_mcp",
    "web_router.providers.exa_mcp",
    "web_router.providers.parallel_mcp",
    "web_router.providers.keenable",
]

# The app loads its own WebRouter search with importlib.import_module (in a worker
# thread, chosen_search._WEBROUTER_SEARCH), which the analyser cannot follow either.
# Naming it brings in the modules it imports with plain import statements.
_SEARCH_MODULE = "modules.documents.web_sources.web_search.webrouter_search"


def webrouter_inputs() -> tuple[list, list]:
    """(datas, hiddenimports) the API role needs to search through WebRouter."""
    # Read by path when a router is built and when it prices a call. Nothing else in
    # web_router/data is opened by a search, its 6.5 MB vendor catalog included.
    datas = collect_data_files(
        "web_router", includes=["data/chains.json", "data/prices.json"]
    )
    return datas, [*_VENDOR_MODULES, _SEARCH_MODULE]
