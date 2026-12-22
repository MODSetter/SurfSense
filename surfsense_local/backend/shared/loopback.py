"""Whether a URL names this machine, so a request to it skips the system proxy.

httpx takes its proxy from `HTTP_PROXY` and the like, and on Windows and macOS
from the system's proxy setting too, with no exception for loopback: Python's
`getproxies()` leaves out the system's bypass list. Behind a proxy on another
host, a request to a runtime on 127.0.0.1 then goes to that proxy, which cannot
reach it, and a running runtime reads as down. Every client that only talks to
the app's own processes is made with `trust_env=False`; a configurable one takes
`skip_proxy_for_loopback`'s options. httpx2, the plugins' client, is the same in this.
"""

from ipaddress import ip_address
from typing import Any
from urllib.parse import urlsplit

# This machine's names as httpx mount patterns. A pattern mapped to None sends a
# request straight to its host, and a pattern with a host outranks the
# scheme-wide proxies httpx takes from the environment.
LOOPBACK_PATTERNS = (
    "all://localhost",
    "all://*.localhost",
    "all://127.0.0.1",
    "all://[::1]",
)


def is_loopback_url(url: str) -> bool:
    """True when the URL's host is localhost or a loopback address."""
    host = (urlsplit(url).hostname or "").rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def skip_proxy_for_loopback(url: str = "") -> dict[str, Any]:
    """Options for an httpx client of a URL a user or a model chose. httpx routes
    each request on its own, redirects included: one to this machine goes straight
    there, and one to any other host keeps the environment's proxy. The client
    keeps `trust_env`, so the certificates `SSL_CERT_FILE` or `SSL_CERT_DIR` names
    still count. `url`: where it starts, for a loopback address of its own such as
    127.0.0.2."""
    mounts: dict[str, None] = dict.fromkeys(LOOPBACK_PATTERNS)
    if is_loopback_url(url):
        host = urlsplit(url).hostname or ""
        mounts[f"all://[{host}]" if ":" in host else f"all://{host}"] = None
    return {"mounts": mounts}
