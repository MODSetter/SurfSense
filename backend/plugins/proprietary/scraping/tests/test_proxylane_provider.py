"""Unit tests for the ProxyLaneProvider.

Takes a single full URL; the vendor-specific bit is ProxyLane's
``_c_<CC>`` / ``_s_<id>`` username syntax on ``*.gw.proxylane.dev:10000``
used for geoip-match, country routing and sticky sessions.
"""

import pytest

from proprietary.scraping.config import Config
from proprietary.scraping.proxy.providers.proxylane import ProxyLaneProvider

_URL = "http://acct_c_US:secret@us.gw.proxylane.dev:10000"


@pytest.fixture(autouse=True)
def _clear_proxy_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Config, "PROXY_URL", None)


def test_location_reads_lowercase_country_from_uppercase_param(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Config, "PROXY_URL", _URL)

    assert ProxyLaneProvider().get_location() == "us"


def test_geo_proxy_url_switches_country_and_drops_sub_country_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        Config,
        "PROXY_URL",
        "http://my_team_01_c_US_sd_12_city_New-York_isp_99_asn_7922_zip_10001_os_macos_s_old_ttl_600s_rotm_2:secret@us.gw.proxylane.dev:10000",
    )

    result = ProxyLaneProvider().get_geo_proxy_url("de")

    assert result == "http://my_team_01_c_DE_os_macos:secret@us.gw.proxylane.dev:10000"


def test_geo_proxy_url_same_country_keeps_city_and_isp_but_drops_sticky_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        Config,
        "PROXY_URL",
        "http://acct_c_US_city_Los-Angeles_isp_42_s_old_ttl_72h:secret@us.gw.proxylane.dev:10000",
    )

    result = ProxyLaneProvider().get_geo_proxy_url("US")

    assert (
        result
        == "http://acct_c_US_city_Los-Angeles_isp_42:secret@us.gw.proxylane.dev:10000"
    )


def test_geo_proxy_url_without_country_keeps_base_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Config, "PROXY_URL", _URL)

    assert ProxyLaneProvider().get_geo_proxy_url(None) == _URL
    assert ProxyLaneProvider().get_geo_proxy_url("") == _URL
    assert ProxyLaneProvider().get_geo_proxy_url("   ") == _URL


def test_rejects_invalid_country_length(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Config, "PROXY_URL", _URL)

    with pytest.raises(ValueError, match="2-letter"):
        ProxyLaneProvider().get_geo_proxy_url("usa")


def test_sticky_proxy_url_composes_country_and_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Config, "PROXY_URL", _URL)

    result = ProxyLaneProvider().get_sticky_proxy_url("location-123", "gb")

    assert result == "http://acct_c_GB_s_location123:secret@us.gw.proxylane.dev:10000"


def test_sticky_proxy_url_replaces_existing_session_and_keeps_ttl_and_rotm_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        Config,
        "PROXY_URL",
        "socks5://acct_c_US_city_Chicago_s_old_ttl_600s_rotm_2:secret@eu.gw.proxylane.dev:10000",
    )

    result = ProxyLaneProvider().get_sticky_proxy_url("new1")

    assert (
        result
        == "socks5://acct_c_US_city_Chicago_s_new1_ttl_600s_rotm_2:secret@eu.gw.proxylane.dev:10000"
    )


def test_sticky_proxy_url_bounds_session_to_64_chars_and_rejects_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Config, "PROXY_URL", _URL)
    provider = ProxyLaneProvider()

    with pytest.raises(ValueError):
        provider.get_sticky_proxy_url("---")

    long_id = "slot-" + ("a" * 80)
    result = provider.get_sticky_proxy_url(long_id)
    assert (
        result == f"http://acct_c_US_s_slot{'a' * 60}:secret@us.gw.proxylane.dev:10000"
    )
    assert provider.sticky_slot(long_id) == "slot" + ("a" * 60)


def test_password_with_reserved_characters_round_trips(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        Config,
        "PROXY_URL",
        "http://acct_c_US:p%40ss%2Fw@us.gw.proxylane.dev:10000",
    )

    result = ProxyLaneProvider().get_sticky_proxy_url("s1")

    assert result == "http://acct_c_US_s_s1:p%40ss%2Fw@us.gw.proxylane.dev:10000"


def test_no_country_param_yields_empty_location_and_still_adds_country(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        Config, "PROXY_URL", "http://acct:secret@eu.gw.proxylane.dev:10000"
    )
    provider = ProxyLaneProvider()
    assert provider.get_location() == ""
    assert (
        provider.get_sticky_proxy_url("job01", "jp")
        == "http://acct_c_JP_s_job01:secret@eu.gw.proxylane.dev:10000"
    )


def test_unconfigured_returns_none() -> None:
    provider = ProxyLaneProvider()

    assert provider.get_proxy_url() is None
    assert provider.get_requests_proxies() is None
    assert provider.get_playwright_proxy() is None
    assert provider.get_location() == ""
    assert provider.get_sticky_proxy_url("s1") is None


def test_playwright_proxy_from_base_parse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Config, "PROXY_URL", _URL)

    assert ProxyLaneProvider().get_playwright_proxy() == {
        "server": "http://us.gw.proxylane.dev:10000",
        "username": "acct_c_US",
        "password": "secret",
    }


def test_sticky_slot_is_the_id_the_username_carries() -> None:
    provider = ProxyLaneProvider()

    assert provider.sticky_slot("ab-12") == provider.sticky_slot("ab12") == "ab12"
    assert provider.sticky_slot("ab13") != provider.sticky_slot("ab12")


@pytest.mark.parametrize(
    (
        "configured_url",
        "expected_loc",
        "target_country",
        "expected_geo",
        "expected_sticky",
    ),
    [
        (
            "http://user_s_01_c_US:secret@us.gw.proxylane.dev:10000",
            "us",
            "de",
            "http://user_s_01_c_DE:secret@us.gw.proxylane.dev:10000",
            "http://user_s_01_c_DE_s_job9:secret@us.gw.proxylane.dev:10000",
        ),
        (
            "http://team_c_gb_c_US:secret@us.gw.proxylane.dev:10000",
            "us",
            "gb",
            "http://team_c_gb_c_GB:secret@us.gw.proxylane.dev:10000",
            "http://team_c_gb_c_GB_s_job9:secret@us.gw.proxylane.dev:10000",
        ),
        (
            "http://my_city_bot_os_linux_acct_c_US:secret@us.gw.proxylane.dev:10000",
            "us",
            "de",
            "http://my_city_bot_os_linux_acct_c_DE:secret@us.gw.proxylane.dev:10000",
            "http://my_city_bot_os_linux_acct_c_DE_s_job9:secret@us.gw.proxylane.dev:10000",
        ),
    ],
)
def test_preserves_base_usernames_containing_param_like_tokens(
    monkeypatch: pytest.MonkeyPatch,
    configured_url: str,
    expected_loc: str,
    target_country: str,
    expected_geo: str,
    expected_sticky: str,
) -> None:
    monkeypatch.setattr(Config, "PROXY_URL", configured_url)
    provider = ProxyLaneProvider()

    assert provider.get_location() == expected_loc
    assert provider.get_geo_proxy_url(target_country) == expected_geo
    assert provider.get_sticky_proxy_url("job9", target_country) == expected_sticky
