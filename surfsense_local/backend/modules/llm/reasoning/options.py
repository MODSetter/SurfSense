"""Reasoning controls a selected model exposes to the composer."""

from modules.llm.catalog.remote.manifest.loader import remote_lookup
from modules.llm.catalog.remote.rows import CUSTOM
from modules.llm.models import SelectedModel
from modules.llm.schemas import ReasoningControlRead

__all__ = ["reasoning_options_for"]


def reasoning_options_for(
    selected: SelectedModel, catalog_provider: str | None
) -> list[ReasoningControlRead]:
    if selected.provider != "openai_compatible":
        return []
    settings = selected.settings or {}
    if "reasoning_options" in settings:
        raw = settings["reasoning_options"] or []
    else:
        provider = None if catalog_provider == CUSTOM else catalog_provider
        raw = remote_lookup().reasoning_options(selected.name, provider) or []
    return [
        ReasoningControlRead(
            kind=option["type"],
            values=option.get("values", []),
            min=option.get("min"),
            max=option.get("max"),
        )
        for option in raw
        if option.get("type") in {"effort", "toggle", "budget_tokens"}
    ]


def remember_reasoning_options(
    selected: SelectedModel, options: tuple[dict, ...]
) -> None:
    settings = dict(selected.settings or {})
    if options:
        settings["reasoning_options"] = [dict(option) for option in options]
    else:
        settings.pop("reasoning_options", None)
    selected.settings = settings or None
