"""A turn may carry only a reasoning level its selected model exposes."""

import pytest

from modules.llm.model_type import ModelType
from modules.llm.models import ProviderConnection, SelectedModel
from modules.llm.reasoning.choice import (
    UnsupportedReasoningChoiceError,
    reasoning_effort_for,
)
from modules.llm.reasoning.options import reasoning_options_for
from modules.llm.schemas import ReasoningChoice
from modules.llm.subscriptions.claude.account import CLAUDE_PLAN

pytestmark = pytest.mark.unit


def _selected(
    *,
    settings: dict | None = None,
    connection: ProviderConnection | None = None,
) -> SelectedModel:
    return SelectedModel(
        model_type=ModelType.TEXT_GEN,
        provider="openai_compatible",
        connection_id=1,
        name="any-model",
        settings=settings,
        connection=connection,
    )


def test_a_declared_level_becomes_the_wire_value() -> None:
    """A level saved with the model is the value sent to its endpoint."""
    selected = _selected(
        settings={
            "reasoning_options": [
                {"type": "effort", "values": ["low", "high", "max"]}
            ]
        }
    )

    assert (
        reasoning_effort_for(
            selected,
            "custom",
            ReasoningChoice(kind="effort", value="max"),
        )
        == "max"
    )


def test_a_level_the_model_does_not_declare_is_refused() -> None:
    """A level absent from the model's controls never reaches the endpoint."""
    selected = _selected(
        settings={
            "reasoning_options": [
                {"type": "effort", "values": ["low", "high"]}
            ]
        }
    )

    with pytest.raises(UnsupportedReasoningChoiceError):
        reasoning_effort_for(
            selected,
            "custom",
            ReasoningChoice(kind="effort", value="max"),
        )


def test_invalid_stored_controls_are_skipped() -> None:
    """A malformed snapshot cannot break every later selection read."""
    selected = _selected(
        settings={
            "reasoning_options": [
                {"type": ["effort"], "values": ["low"]},
                {"type": "effort", "values": None},
            ]
        }
    )

    assert reasoning_options_for(selected, "custom") == []


def test_claude_plan_does_not_advertise_effort() -> None:
    """The Claude plan client cannot carry a chosen effort yet."""
    connection = ProviderConnection(
        label="Claude",
        provider="openai_compatible",
        base_url="https://api.anthropic.com",
        catalog_provider="anthropic",
        auth_kind=CLAUDE_PLAN,
    )
    selected = _selected(
        settings={
            "reasoning_options": [
                {"type": "effort", "values": ["low", "high"]}
            ]
        },
        connection=connection,
    )

    assert reasoning_options_for(selected, "anthropic") == []
    with pytest.raises(UnsupportedReasoningChoiceError):
        reasoning_effort_for(
            selected,
            "anthropic",
            ReasoningChoice(kind="effort", value="high"),
        )
