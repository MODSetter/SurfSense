"""Reasoning controls a selected model exposes to the composer."""

from modules.llm.catalog.remote.manifest.loader import remote_lookup
from modules.llm.catalog.remote.rows import CUSTOM
from modules.llm.models import SelectedModel
from modules.llm.reasoning.discovery import normalize_reasoning_options
from modules.llm.schemas import ReasoningControlRead
from modules.llm.subscriptions.claude.account import CLAUDE_PLAN

__all__ = ["forget_reasoning_options", "reasoning_options_for", "remember_reasoning_options"]


def reasoning_options_for(
    selected: SelectedModel, catalog_provider: str | None
) -> list[ReasoningControlRead]:
    if selected.provider != "openai_compatible":
        return []
    if selected.connection is not None and selected.connection.auth_kind == CLAUDE_PLAN:
        return []
    settings = selected.settings or {}
    if "reasoning_options" in settings:
        raw = normalize_reasoning_options(settings["reasoning_options"])
        if not raw:
            provider = None if catalog_provider == CUSTOM else catalog_provider
            raw = normalize_reasoning_options(
                remote_lookup().reasoning_options(selected.name, provider)
            )
    else:
        provider = None if catalog_provider == CUSTOM else catalog_provider
        raw = normalize_reasoning_options(
            remote_lookup().reasoning_options(selected.name, provider)
        )
    return [
        ReasoningControlRead(
            kind=option["type"],
            values=option.get("values", []),
            min=option.get("min"),
            max=option.get("max"),
        )
        for option in raw
    ]


def remember_reasoning_options(
    selected: SelectedModel, options: tuple[dict, ...]
) -> None:
    normalized = normalize_reasoning_options(options)
    settings = dict(selected.settings or {})
    if normalized:
        settings["reasoning_options"] = [dict(option) for option in normalized]
    else:
        settings.pop("reasoning_options", None)
    selected.settings = settings or None


def forget_reasoning_options(selected: SelectedModel) -> None:
    settings = dict(selected.settings or {})
    settings.pop("reasoning_options", None)
    selected.settings = settings or None
