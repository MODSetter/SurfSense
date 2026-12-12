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
