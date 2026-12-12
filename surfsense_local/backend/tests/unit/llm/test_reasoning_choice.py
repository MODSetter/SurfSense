"""A turn may carry only a reasoning level its selected model exposes."""

import pytest

from modules.llm.model_type import ModelType
from modules.llm.models import SelectedModel
from modules.llm.reasoning.choice import (
    UnsupportedReasoningChoiceError,
    reasoning_effort_for,
)
from modules.llm.schemas import ReasoningChoice

pytestmark = pytest.mark.unit


def _selected(*, settings: dict | None = None) -> SelectedModel:
    return SelectedModel(
        model_type=ModelType.TEXT_GEN,
        provider="openai_compatible",
        connection_id=1,
        name="any-model",
        settings=settings,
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
