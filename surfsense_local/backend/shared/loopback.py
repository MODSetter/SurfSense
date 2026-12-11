"""Whether a URL names this machine, so a request to it skips the system proxy.

httpx takes its proxy from `HTTP_PROXY` and the like, and on Windows and macOS
from the system's proxy setting too, with no exception for loopback: Python's
`getproxies()` leaves out the system's bypass list. Behind a proxy on another
host, a request to a runtime on 127.0.0.1 then goes to that proxy, which cannot
reach it, and a running runtime reads as down. Every client that only talks to
the app's own processes is made with `trust_env=False`; a configurable one asks
`is_loopback_url` first.
"""

from ipaddress import ip_address
from urllib.parse import urlsplit


def is_loopback_url(url: str) -> bool:
    """True when the URL's host is localhost or a loopback address."""
    host = (urlsplit(url).hostname or "").rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False
