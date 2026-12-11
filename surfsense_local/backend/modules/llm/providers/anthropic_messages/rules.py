"""What one Claude model accepts in a request, as the remote manifest records it.

The Messages API rejects a field a model does not take: a temperature on a
model that fixes its sampling, a thinking budget on one that only thinks
adaptively. The manifest says which is which, so the request never guesses.
"""

from dataclasses import dataclass
from typing import Literal

from modules.llm.catalog.remote.manifest.schema import RemoteModel

# How a model is asked to show its thinking. `adaptive` models decide their own
# depth; `budget` models (the 4.6 line and older) take a token count; `none` do
# not think at all.
Thinking = Literal["adaptive", "budget", "none"]


@dataclass(frozen=True)
class ModelRules:
    thinking: Thinking = "adaptive"
    # Whether `temperature` is accepted. False is the safe reading: a model
    # that fixes its sampling answers a temperature with a 400.
    sampling: bool = False
    # The most tokens one reply may ask for, or None when nothing says.
    output_limit: int | None = None
    # The window, for when the API's own model card cannot be read.
    context: int | None = None


# A model the manifest does not carry is newer than the manifest, and every
# Claude released since Opus 4.7 thinks adaptively and fixes its sampling.
UNKNOWN = ModelRules()


def rules_from(model: RemoteModel | None) -> ModelRules:
    """The rules a manifest entry states, or `UNKNOWN` where there is none."""
    if model is None:
        return UNKNOWN
    return ModelRules(
        thinking=_thinking(model),
        sampling=model.temperature is True,
        output_limit=model.output_limit,
        context=model.context,
    )


def _thinking(model: RemoteModel) -> Thinking:
    if model.reasoning is False:
        return "none"
    kinds = {option.get("type") for option in model.reasoning_options or []}
    # A listed budget wins: the manifest gives Opus 4.5, which refuses adaptive,
    # the same options as the 4.6 models, which take a budget as well.
    if "budget_tokens" in kinds:
        return "budget"
    if "effort" in kinds or "toggle" in kinds:
        return "adaptive"
    return "adaptive" if model.reasoning else "none"
