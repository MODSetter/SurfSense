"""The keyless vendors a WebRouter search may try, in order, each with the host it calls.

Kept apart from the search, which imports WebRouter: the hosts are named in the consent
question on every install, while WebRouter is loaded only by a search that uses it.
SurfSense walks the vendors itself rather than through WebRouter's own fallback, so each
host is checked right before it is sent the query, and a vendor a later WebRouter adds is
never asked.
"""

KEYLESS_CHAIN = (
    ("nimble", {"allow_keyless": True}, "sdk.nimbleway.com"),
    ("tavily", {"allow_keyless": True}, "api.tavily.com"),
    ("you-mcp", {}, "api.you.com"),
    ("exa-mcp", {}, "mcp.exa.ai"),
    ("parallel-mcp", {}, "search.parallel.ai"),
    ("keenable", {"allow_keyless": True}, "api.keenable.ai"),
)
WEBROUTER_HOSTS = tuple(host for _, _, host in KEYLESS_CHAIN)
