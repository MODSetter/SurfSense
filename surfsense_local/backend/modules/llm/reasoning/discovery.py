"""Read reasoning controls a model listing states, without guessing them."""

from typing import Any

__all__ = ["reasoning_options_of"]


def reasoning_options_of(entry: dict[str, Any]) -> tuple[dict, ...]:
    declared = entry.get("reasoning_options")
    if isinstance(declared, list):
        controls = tuple(
            option
            for option in declared
            if isinstance(option, dict)
            and option.get("type") in {"effort", "toggle", "budget_tokens"}
        )
        if controls:
            return controls

    levels = entry.get("reasoning_levels")
    if isinstance(levels, list):
        values = _strings(levels)
        if values:
            return ({"type": "effort", "values": values},)

    supported = entry.get("supported_reasoning_levels")
    if isinstance(supported, list):
        values = _strings(
            level.get("effort") if isinstance(level, dict) else level
            for level in supported
        )
        if values:
            return ({"type": "effort", "values": values},)

    reasoning = entry.get("reasoning")
    if isinstance(reasoning, dict):
        values = _strings(reasoning.get("supported_efforts"))
        if values:
            return ({"type": "effort", "values": values},)
    return ()


def _strings(values: object) -> list[str]:
    if not isinstance(values, (list, tuple, set)):
        return []
    seen: dict[str, None] = {}
    for value in values:
        if isinstance(value, str) and value.strip():
            seen.setdefault(value.strip(), None)
    return list(seen)
