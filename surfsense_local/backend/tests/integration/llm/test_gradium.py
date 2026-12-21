"""A native Gradium connection, through the API."""

import json

import pytest
from httpx import AsyncClient

from modules.llm.connections import gradium_router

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


async def test_renaming_without_a_key_keeps_it(client: AsyncClient) -> None:
    """A rename does not require the user to enter the key again."""
    saved = await _connect(client)
    reply = await client.put(
        f"/llm/connections/{saved['id']}",
        json={"label": "Renamed", "base_url": ADDRESS},
    )
    assert reply.status_code == 200
    assert reply.json()["has_api_key"] is True
