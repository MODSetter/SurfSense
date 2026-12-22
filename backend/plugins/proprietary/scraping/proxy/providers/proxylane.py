"""ProxyLane residential / rotating proxy provider.

Takes the shared ``SCRAPING_PROXY_URL`` env, like ``dataimpulse`` and ``nodemaven``.
What it adds is ProxyLane's username syntax on ``*.gw.proxylane.dev:10000``,
``<login>_<param>_<value>_...``:

* :meth:`get_location` reads the trailing ``_c_<CC>`` parameter so the crawler's
  geoip-match can align the browser locale with the exit country.
* Country routing and sticky sessions rewrite the trailing parameter block with
  uppercase ``_c_<CC>`` and alphanumeric ``_s_<id>`` (1..64 characters) without
  touching underscores inside ``<login>`` itself.

Rotation happens server-side: a fresh exit IP per connection without ``_s_<id>``.

Example URL::

    http://your_login_c_US:your_password@us.gw.proxylane.dev:10000  # pragma: allowlist secret

``sd`` (region), ``city``, ``isp``, ``asn`` and ``zip`` belong to a country, so
they are dropped when the country is changed and kept otherwise; ``os`` is kept
across countries, and ``ttl`` / ``rotm`` stay attached to sticky sessions in
ProxyLane's canonical suffix order.
"""

import re
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from proprietary.scraping.config import Config
from proprietary.scraping.proxy.base import ProxyProvider

_TRAILING_PARAMS_RE = re.compile(
    r"^(?P<base>.+?)"
    r"(?P<loc>_c_(?P<c>[A-Za-z]{2})"
    r"(?:_(?:sd_[0-9]{1,12}|city_[^_]+|isp_[0-9]{1,12}|asn_[0-9]{1,10}|zip_[A-Za-z0-9-]{1,16}))*"
    r"|_asn_[0-9]{1,10})?"
    r"(?:_os_(?P<os>windows|macos|linux|android|ios))?"
    r"(?:_s_(?P<s>[A-Za-z0-9]{1,64})"
    r"(?P<ttl>_ttl_(?:72h|[0-9]{1,6}s))?"
    r"(?P<rotm>_rotm_[012])?)?$"
)
_MAX_SESSION_LEN = 64


def _safe_session_id(session_id: str) -> str:
    # "_" separates parameters in the username; ProxyLane accepts 1..64 alphanumeric chars.
    safe_id = re.sub(r"[^A-Za-z0-9]", "", session_id)[:_MAX_SESSION_LEN]
    if not safe_id:
        raise ValueError("session_id must contain at least one letter or digit")
    return safe_id


def _safe_country(country: str | None) -> str | None:
    if country is None:
        return None
    cleaned = country.strip()
    if not cleaned:
        return None
    safe_country = re.sub(r"[^a-z]", "", cleaned.lower())
    if len(safe_country) != 2:
        raise ValueError("country must be a 2-letter ISO code")
    return safe_country


def _split_username_params(raw_username: str) -> re.Match[str] | None:
    if not raw_username:
        return None
    return _TRAILING_PARAMS_RE.match(raw_username)


class ProxyLaneProvider(ProxyProvider):
    """Provider for a ProxyLane proxy URL in the shared ``SCRAPING_PROXY_URL`` env."""

    name = "proxylane"

    def get_proxy_url(self) -> str | None:
        url = (Config.PROXY_URL or "").strip()
        return url or None

    def get_location(self) -> str:
        """Lowercase country from the trailing ``_c_<CC>`` username parameter, or ``""``."""
        url = self.get_proxy_url()
        if not url:
            return ""
        parsed = _split_username_params(unquote(urlsplit(url).username or ""))
        if not parsed or not parsed.group("c"):
            return ""
        return parsed.group("c").lower()

    def _rewrite_proxy_url(
        self, *, country: str | None = None, session_id: str | None = None
    ) -> str | None:
        url = self.get_proxy_url()
        if not url:
            return None
        parts = urlsplit(url)
        raw_username = unquote(parts.username or "")
        safe_country = _safe_country(country)
        safe_session = _safe_session_id(session_id) if session_id is not None else None
        if not raw_username:
            return url

        parsed = _split_username_params(raw_username)
        if parsed is None:
            base = raw_username
            loc_suffix = ""
            cur_country = ""
            os_val = None
            ttl_suffix = None
            rotm_suffix = None
        else:
            base = parsed.group("base")
            loc_suffix = parsed.group("loc") or ""
            cur_country = (parsed.group("c") or "").lower()
            os_val = parsed.group("os")
            ttl_suffix = parsed.group("ttl")
            rotm_suffix = parsed.group("rotm")

        username = base
        if safe_country is not None and safe_country != cur_country:
            username += f"_c_{safe_country.upper()}"
        else:
            username += loc_suffix

        if os_val:
            username += f"_os_{os_val}"

        if safe_session is not None:
            username += f"_s_{safe_session}"
            if ttl_suffix:
                username += ttl_suffix
            if rotm_suffix:
                username += rotm_suffix

        userinfo = quote(username, safe="")
        if parts.password is not None:
            userinfo += f":{quote(unquote(parts.password), safe='')}"
        netloc = f"{userinfo}@{parts.hostname or ''}"
        if parts.port:
            netloc += f":{parts.port}"
        return urlunsplit(
            (parts.scheme, netloc, parts.path, parts.query, parts.fragment)
        )

    def get_geo_proxy_url(self, country: str | None = None) -> str | None:
        """Return the configured URL routed to ``country`` when one is given."""
        if not _safe_country(country):
            return self.get_proxy_url()
        return self._rewrite_proxy_url(country=country)

    def get_sticky_proxy_url(
        self, session_id: str, country: str | None = None
    ) -> str | None:
        """Return the configured URL with a session id and optional country."""
        return self._rewrite_proxy_url(country=country, session_id=session_id)

    def sticky_slot(self, session_id: str) -> object:
        # The id is sanitised and bounded to 64 chars before reaching the username.
        return _safe_session_id(session_id)
