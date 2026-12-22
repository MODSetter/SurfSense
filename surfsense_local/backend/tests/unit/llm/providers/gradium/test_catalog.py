"""Gradium's voice catalog, against stubs shaped as the live API answered."""

import httpx
import pytest

from modules.llm.providers.gradium.catalog import CatalogReadError, catalog_voices
from modules.llm.voices.voice import Voice

pytestmark = pytest.mark.unit

BASE = "https://api.gradium.ai/api"


def _entry(uid: str, name: str, gender: str = "Female", language: str = "en") -> dict:
    return {
        "uid": uid,
        "name": name,
        "gender": gender,
        "language": language,
        "locale": f"{language}-us",
        "is_catalog": True,
        "rank": 0.51,
    }


def _serving(entries: list[dict], seen: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        skip = int(request.url.params["skip"])
        limit = int(request.url.params["limit"])
        return httpx.Response(200, json=entries[skip : skip + limit])

    return httpx.MockTransport(handler)


def test_every_page_is_read_with_the_key_in_the_order_gradium_ranks_them() -> None:
    """The API answers 100 by default; a short page is the last."""
    entries = [_entry(f"id{n:04d}", f"Voice {n}") for n in range(2500)]
    seen: list[httpx.Request] = []

    voices = catalog_voices(BASE, "k", transport=_serving(entries, seen))

    assert [voice.id for voice in voices] == [entry["uid"] for entry in entries]
    assert [r.url.params["skip"] for r in seen] == ["0", "1000", "2000"]
    assert all(r.url.path == "/api/voices/" for r in seen)
    assert all(r.url.params["include_catalog"] == "true" for r in seen)
    assert all(r.headers["x-api-key"] == "k" for r in seen)


def test_a_voice_states_its_name_gender_and_language() -> None:
    """The brief groups by gender and offers what each voice speaks."""
    entries = [
        _entry("a", "Owen", "Male", "en"),
        _entry("b", "Maddyness", "Female", "fr"),
        _entry("c", "Claude", "Neutral", "fr"),
    ]

    voices = catalog_voices(BASE, "k", transport=_serving(entries, []))

    assert voices == [
        Voice("a", "Owen", "male", ("en",)),
        Voice("b", "Maddyness", "female", ("fr",)),
        Voice("c", "Claude", None, ("fr",)),
    ]


def test_voices_sharing_a_name_are_told_apart_by_their_id() -> None:
    """A picker chooses by what it shows, and Gradium's names repeat."""
    entries = [_entry("Abcdefgh123", "Lea"), _entry("Zyxwvuts987", "Lea")]

    voices = catalog_voices(BASE, "k", transport=_serving(entries, []))

    assert [voice.label for voice in voices] == ["Lea (Abcdefgh)", "Lea (Zyxwvuts)"]


def test_a_refusal_says_what_gradium_said() -> None:
    """A revoked key must show as such, not as an empty catalog."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"detail": "Invalid API key"})

    with pytest.raises(CatalogReadError, match="Invalid API key"):
        catalog_voices(BASE, "k", transport=httpx.MockTransport(handler))


def test_a_reply_that_is_not_a_list_is_refused() -> None:
    """Anything but a list of voices is not read as an empty catalog."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"voices": []})

    with pytest.raises(CatalogReadError):
        catalog_voices(BASE, "k", transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    "entry",
    [
        {"uid": ["a"], "name": "Lea"},
        {"uid": "a", "name": ["Lea"]},
        {"uid": "a", "name": "Lea", "gender": ["Female"]},
        {"uid": "a", "name": "Lea", "language": {"code": "fr"}},
    ],
)
def test_a_voice_with_a_field_of_the_wrong_kind_is_refused(entry: dict) -> None:
    """Refused as unreadable, so the roster falls back to the typed ids."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[entry])

    with pytest.raises(CatalogReadError):
        catalog_voices(BASE, "k", transport=httpx.MockTransport(handler))


def test_a_voice_stating_only_its_id_is_read() -> None:
    """Name, gender and language are optional."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[{"uid": "a", "name": None}])

    voices = catalog_voices(BASE, "k", transport=httpx.MockTransport(handler))

    assert voices == [Voice("a", "a", None, ())]
