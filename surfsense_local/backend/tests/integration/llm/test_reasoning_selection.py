"""A selected model reports the reasoning levels its provider declares."""

import pytest
from httpx import AsyncClient

from . import conftest

pytestmark = pytest.mark.integration


async def test_selection_reports_reasoning_levels(
    client: AsyncClient,
    openai_server: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A reviewed provider's levels reach the composer with its selection."""
    model = "gpt-5.6-sol"
    monkeypatch.setattr(
        conftest, "REMOTE_MODELS", [{"id": model}, *conftest.REMOTE_MODELS]
    )
    connection = (
        await client.post(
            "/llm/connections",
            json={
                "label": "reasoning",
                "provider": "openai_compatible",
                "base_url": openai_server,
                "api_key": "secret",
                "catalog_provider": "openai",
            },
        )
    ).json()
    await client.put(
        "/llm/selection/text_gen",
        json={
            "provider": "openai_compatible",
            "connection_id": connection["id"],
            "name": model,
        },
    )

    selected = (await client.get("/llm/selection/text_gen")).json()

    assert selected["reasoning_options"] == [
        {
            "kind": "effort",
            "values": ["none", "low", "medium", "high", "xhigh", "max"],
            "min": None,
            "max": None,
        }
    ]


async def test_selection_keeps_levels_a_custom_listing_declares(
    client: AsyncClient,
    openai_server: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A custom gateway's own levels survive choosing its model."""
    model = "gateway/deepseek"
    monkeypatch.setattr(
        conftest,
        "REMOTE_MODELS",
        [
            {
                "id": model,
                "reasoning": True,
                "reasoning_levels": ["none", "low", "high", "max"],
            },
            *conftest.REMOTE_MODELS,
        ],
    )
    connection = (
        await client.post(
            "/llm/connections",
            json={
                "label": "custom reasoning",
                "provider": "openai_compatible",
                "base_url": openai_server,
                "api_key": "secret",
                "catalog_provider": "custom",
            },
        )
    ).json()
    chosen = await client.put(
        "/llm/selection/text_gen",
        json={
            "provider": "openai_compatible",
            "connection_id": connection["id"],
            "name": model,
            "allow_unlisted": True,
        },
    )
    assert chosen.status_code == 200, chosen.text

    selected = (await client.get("/llm/selection/text_gen")).json()

    assert selected["reasoning_options"] == [
        {
            "kind": "effort",
            "values": ["none", "low", "high", "max"],
            "min": None,
            "max": None,
        }
    ]


async def test_connection_endpoint_change_forgets_saved_controls(
    client: AsyncClient,
    openai_server: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Label edits keep controls; a new endpoint invalidates the old snapshot."""
    model = "gateway/reasoning"
    monkeypatch.setattr(
        conftest,
        "REMOTE_MODELS",
        [
            {"id": model, "reasoning_levels": ["low", "high"]},
            *conftest.REMOTE_MODELS,
        ],
    )
    connection = (
        await client.post(
            "/llm/connections",
            json={
                "label": "custom reasoning",
                "provider": "openai_compatible",
                "base_url": openai_server,
                "api_key": "secret",
                "catalog_provider": "custom",
            },
        )
    ).json()
    chosen = await client.put(
        "/llm/selection/text_gen",
        json={
            "provider": "openai_compatible",
            "connection_id": connection["id"],
            "name": model,
        },
    )
    assert chosen.status_code == 200, chosen.text

    renamed = await client.put(
        f"/llm/connections/{connection['id']}",
        json={
            "label": "renamed gateway",
            "provider": "openai_compatible",
            "base_url": openai_server,
            "catalog_provider": "custom",
        },
    )
    assert renamed.status_code == 200, renamed.text
    retained = (await client.get("/llm/selection/text_gen")).json()
    assert retained["reasoning_options"][0]["values"] == ["low", "high"]

    moved = await client.put(
        f"/llm/connections/{connection['id']}",
        json={
            "label": "renamed gateway",
            "provider": "openai_compatible",
            "base_url": "http://127.0.0.1:1",
            "catalog_provider": "custom",
            "allow_unverified": True,
        },
    )
    assert moved.status_code == 200, moved.text
    cleared = (await client.get("/llm/selection/text_gen")).json()
    assert cleared["reasoning_options"] == []
