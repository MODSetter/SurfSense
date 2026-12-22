"""A native Gradium connection, through the API."""

import json

import pytest
from httpx import AsyncClient

from modules.llm.connections import gradium_router
from modules.llm.providers.gradium.catalog import CatalogReadError
from modules.llm.voices import roster
from modules.llm.voices.voice import Voice

pytestmark = pytest.mark.integration

URL = "/llm/connections/gradium"
ADDRESS = "http://127.0.0.1:9"


@pytest.fixture(autouse=True)
def loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its fixed address, moved where egress needs no grant."""
    monkeypatch.setattr(gradium_router, "API_URL", ADDRESS)


async def _connect(client: AsyncClient) -> dict:
    """A connection with a key."""
    reply = await client.post(URL, json={"label": "Duplex", "api_key": "secret"})
    assert reply.status_code == 201, reply.text
    return reply.json()


async def test_a_key_connects_to_audio_alone_and_is_never_returned(
    client: AsyncClient,
) -> None:
    """The key is stored, and no route gives it back."""
    saved = await _connect(client)

    assert saved["auth_kind"] == "gradium"
    assert saved["base_url"] == ADDRESS
    assert saved["has_api_key"] is True
    assert saved["serves"] == ["audio_gen"]
    assert "secret" not in json.dumps((await client.get("/llm/connections")).json())


async def test_its_full_duplex_model_is_offered_without_asking_the_server(
    client: AsyncClient,
) -> None:
    """Gradium lists no models, so nothing is reached to read them."""
    saved = await _connect(client)

    listed = (await client.get(f"/llm/connections/{saved['id']}/models")).json()

    assert [(m["name"], m["selectable_for"]) for m in listed] == [
        ("full-duplex-tts", ["audio_gen"])
    ]


async def test_editing_renames_and_keeps_the_address(client: AsyncClient) -> None:
    """Its address is not the user's to change."""
    saved = await _connect(client)
    url = f"/llm/connections/{saved['id']}"
    write = {"label": "Renamed", "base_url": "https://elsewhere.example/v1"}

    renamed = await client.put(url, json={**write, "api_key": "other"})

    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["label"] == "Renamed"
    assert renamed.json()["base_url"] == ADDRESS


@pytest.mark.parametrize("key", [None, "", "   "])
async def test_an_edit_cannot_leave_it_with_no_key(
    client: AsyncClient, key: str | None
) -> None:
    """Null clears a key elsewhere, but this connection is nothing without one."""
    saved = await _connect(client)

    reply = await client.put(
        f"/llm/connections/{saved['id']}",
        json={"label": "Renamed", "base_url": ADDRESS, "api_key": key},
    )

    assert reply.status_code == 422


async def test_labels_are_trimmed_before_validation_and_uniqueness_checks(
    client: AsyncClient,
) -> None:
    """Creation and rename must agree on which names are distinct."""

    async def create(label: str):
        return await client.post(URL, json={"label": label, "api_key": "secret"})

    assert (await create("   ")).status_code == 422
    saved = await create(" Duplex ")
    assert saved.status_code == 201
    assert saved.json()["label"] == "Duplex"
    assert (await create("Duplex")).status_code == 409


@pytest.mark.parametrize("key", ["", "   "])
async def test_creation_requires_a_key(client: AsyncClient, key: str) -> None:
    """A blank key cannot authenticate speech."""
    reply = await client.post(URL, json={"label": "Duplex", "api_key": key})
    assert reply.status_code == 422


async def test_a_key_a_header_cannot_carry_is_refused(client: AsyncClient) -> None:
    """Saved, it would fail every catalog read and voicing before reaching Gradium."""
    created = await client.post(URL, json={"label": "Duplex", "api_key": "clé"})
    saved = await _connect(client)
    edited = await client.put(
        f"/llm/connections/{saved['id']}",
        json={"label": "Duplex", "base_url": ADDRESS, "api_key": "clé"},
    )

    assert created.status_code == 422
    assert edited.status_code == 422


async def test_renaming_without_a_key_keeps_it(client: AsyncClient) -> None:
    """A rename does not require the user to enter the key again."""
    saved = await _connect(client)
    reply = await client.put(
        f"/llm/connections/{saved['id']}",
        json={"label": "Renamed", "base_url": ADDRESS},
    )
    assert reply.status_code == 200
    assert reply.json()["has_api_key"] is True


async def test_it_is_offered_only_where_it_voices(client: AsyncClient) -> None:
    """The screen asks which slots offer it, so no picker decides."""
    reply = await client.get(URL)

    assert reply.status_code == 200, reply.text
    assert reply.json() == {"serves": ["audio_gen"]}


async def test_connecting_asks_for_gradium_first_and_saves_nothing_until_allowed(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app turns this refusal into its Allow question, as for ElevenLabs."""
    monkeypatch.setattr(gradium_router, "API_URL", "https://api.gradium.ai/api")

    denied = await client.post(URL, json={"label": "Duplex", "api_key": "secret"})

    assert denied.status_code == 403
    assert denied.json()["detail"]["destination"] == "host:api.gradium.ai"
    assert (await client.get("/llm/connections")).json() == []

    allowed = await client.put(
        "/egress",
        json={"destinations": ["host:api.gradium.ai"], "enabled": True},
    )
    assert allowed.status_code == 200, allowed.text
    saved = await client.post(URL, json={"label": "Duplex", "api_key": "secret"})
    assert saved.status_code == 201, saved.text


CATALOG = [
    Voice("owen-id", "Owen", "male", ("en",)),
    Voice("laurel-id", "Laurel", "female", ("en",)),
]


async def _choose(client: AsyncClient) -> int:
    """Gradium's model in the audio slot, and a workspace to brief a podcast in."""
    saved = await _connect(client)
    chosen = await client.put(
        "/llm/selection/audio_gen",
        json={
            "provider": "openai_compatible",
            "connection_id": saved["id"],
            "name": "full-duplex-tts",
        },
    )
    assert chosen.status_code == 200, chosen.text
    return (await client.post("/workspaces", json={"name": "Pod"})).json()["id"]


async def test_its_catalog_is_offered_beside_the_ids_the_user_added(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A voice not in the catalog, such as the default, can still be typed."""
    monkeypatch.setattr(roster, "catalog_voices", lambda base, key: CATALOG)
    monkeypatch.setattr(roster, "saved_voices", lambda selected: ["typed-id"])
    workspace = await _choose(client)

    voices = (await client.get("/llm/selection/audio_gen/voices")).json()
    brief = (await client.get(f"/workspaces/{workspace}/studio/podcast/brief")).json()

    assert voices["source"] == "published"
    assert [v["id"] for v in voices["voices"]] == ["owen-id", "laurel-id", "typed-id"]
    assert voices["added"] == ["typed-id"]
    assert voices["voices_page"] is None
    assert brief["voices_source"] == "published"
    assert [(v["id"], v["gender"]) for v in brief["voices"][:2]] == [
        ("owen-id", "male"),
        ("laurel-id", "female"),
    ]
    assert brief["voiced_by"]["voices_page"] is None
    assert brief["max_speakers"] == 3


async def test_an_unread_catalog_says_why_and_sends_the_user_to_gradium_studio(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The voices typed so far stand, and another can still be typed."""

    def refused(base: str, key: str | None) -> list[Voice]:
        raise CatalogReadError("Invalid API key")

    monkeypatch.setattr(roster, "catalog_voices", refused)
    monkeypatch.setattr(roster, "saved_voices", lambda selected: ["typed-id"])
    workspace = await _choose(client)

    voices = (await client.get("/llm/selection/audio_gen/voices")).json()
    brief = (await client.get(f"/workspaces/{workspace}/studio/podcast/brief")).json()

    assert voices["source"] == "saved"
    assert [v["id"] for v in voices["voices"]] == ["typed-id"]
    assert voices["problem"] == {"code": "list_failed", "message": "Invalid API key"}
    assert voices["voices_page"] == "https://studio.gradium.ai/"
    assert brief["voiced_by"]["voices_page"] == "https://studio.gradium.ai/"
