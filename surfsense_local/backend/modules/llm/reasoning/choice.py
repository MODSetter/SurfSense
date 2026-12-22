"""Validate one composer choice against the selected model's controls."""

from modules.llm.models import SelectedModel
from modules.llm.reasoning.options import reasoning_options_for
from modules.llm.schemas import ReasoningChoice

__all__ = ["UnsupportedReasoningChoiceError", "reasoning_effort_for"]


class UnsupportedReasoningChoiceError(ValueError):
    pass


def reasoning_effort_for(
    selected: SelectedModel,
    catalog_provider: str | None,
    choice: ReasoningChoice | None,
) -> str | None:
    if choice is None:
        return None
    controls = reasoning_options_for(selected, catalog_provider)
    if choice.kind == "effort":
        for control in controls:
            if control.kind == "effort" and str(choice.value) in control.values:
                return str(choice.value)
    raise UnsupportedReasoningChoiceError(
        "the selected model does not support this reasoning level"
    )
