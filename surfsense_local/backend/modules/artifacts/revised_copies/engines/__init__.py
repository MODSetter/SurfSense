"""The engines that edit a copy of the user's file, one per format: pure functions over files.

Imported on use, so each format loads only its own engine, and by statement: PyInstaller
leaves a module loaded by a name built at run time out of the installed app.
"""

from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from modules.artifacts.revised_copies.engines.report import Report


def engine_for(format: str) -> ModuleType:
    """The engine module for an artifact format: `apply`, and for Word its accept, reject and counts."""
    match format:
        case "docx":
            from modules.artifacts.revised_copies.engines import word as engine
        case "xlsx":
            from modules.artifacts.revised_copies.engines import excel as engine
        case "pptx":
            from modules.artifacts.revised_copies.engines import powerpoint as engine
        case _:
            raise ValueError(f"no engine edits the format {format!r}")
    return engine


def apply_operations(
    format: str, original: Path, operations: list[dict[str, Any]], out: Path
) -> "Report":
    """All or nothing: one refused operation saves nothing (03, the apply report)."""
    return engine_for(format).apply(original, operations, out, partial=False)
