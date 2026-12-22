"""Read and normalize reasoning controls a model listing states."""

from typing import Any

__all__ = ["normalize_reasoning_options", "reasoning_options_of"]

KINDS = frozenset({"effort", "toggle", "budget_tokens"})


def reasoning_options_of(entry: dict[str, Any]) -> tuple[dict, ...]:
    declared = entry.get("reasoning_options")
    if isinstance(declared, list):
        controls = normalize_reasoning_options(declared)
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
            [
                level.get("effort") if isinstance(level, dict) else level
                for level in supported
            ]
        )
        if values:
            return ({"type": "effort", "values": values},)

    reasoning = entry.get("reasoning")
    if isinstance(reasoning, dict):
        values = _strings(reasoning.get("supported_efforts"))
        if values:
            return ({"type": "effort", "values": values},)
    return ()


def normalize_reasoning_options(values: object) -> tuple[dict, ...]:
    """Keep only controls whose shape the selection response can represent."""
    if not isinstance(values, (list, tuple)):
        return ()
    controls: list[dict] = []
    for value in values:
        if not isinstance(value, dict):
            continue
        kind = value.get("type")
        if not isinstance(kind, str) or kind not in KINDS:
            continue
        control: dict[str, object] = {"type": kind}
        if kind == "effort":
            levels = _strings(value.get("values"))
            if not levels:
                continue
            control["values"] = levels
        elif kind == "budget_tokens":
            for bound in ("min", "max"):
                number = value.get(bound)
                if isinstance(number, int) and not isinstance(number, bool) and number >= 0:
                    control[bound] = number
        controls.append(control)
    return tuple(controls)


def _strings(values: object) -> list[str]:
    if not isinstance(values, (list, tuple, set)):
        return []
    seen: dict[str, None] = {}
    for value in values:
        if isinstance(value, str) and value.strip():
            seen.setdefault(value.strip(), None)
    return list(seen)
