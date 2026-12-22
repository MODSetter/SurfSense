"""Every module of ours reaches the installed app, or is left out on purpose.

PyInstaller collects what import statements name, inside functions too, and what
bundling/ names. A module loaded by a name built at run time is neither: it works from
source, where the other tests run, and is missing from the installed app alone.
"""

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

BACKEND = Path(__file__).resolve().parents[3]

# Only scripts/ runs these, except surfsense_docs, which ships as source.
LEFT_OUT = {
    "modules.jobs.packs.seal",
    "modules.llm.catalog.local.engines.audiocpp.builds.in_repo",
    "modules.llm.catalog.local.engines.audiocpp.evidence",
    "modules.llm.catalog.local.engines.sdcpp.builds.in_repo",
    "modules.llm.catalog.local.engines.sdcpp.evidence",
    "worker.document_script.surfsense_docs",
}


def _our_modules() -> dict[str, Path]:
    """Each module's file by its dotted name."""
    files = [BACKEND / "main.py"]
    for package in ("api", "modules", "shared", "worker"):
        files += (BACKEND / package).rglob("*.py")
    return {
        file.relative_to(BACKEND)
        .with_suffix("")
        .as_posix()
        .removesuffix("/__init__")
        .replace("/", "."): file
        for file in files
    }


def _imported(file: Path) -> set[str]:
    """What its import statements name, each a module or something in one."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {f"{node.module}.{alias.name}" for alias in node.names}
    return names


def _named_in_bundling() -> set[str]:
    """Every string there, the hidden imports among them."""
    return {
        node.value
        for file in (BACKEND / "bundling").glob("*.py")
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def test_every_module_is_collected_or_left_out_on_purpose() -> None:
    """Followed from the frozen entry, as PyInstaller does."""
    ours = _our_modules()
    collected: set[str] = set()
    to_follow = _imported(BACKEND / "frozen_entry.py") | _named_in_bundling()
    while to_follow:
        parts = to_follow.pop().split(".")
        # Importing a module imports every package above it.
        for end in range(1, len(parts) + 1):
            name = ".".join(parts[:end])
            if name in ours and name not in collected:
                collected.add(name)
                to_follow |= _imported(ours[name])

    assert set(ours) - collected == LEFT_OUT, (
        "Import it with a statement, inside a function if it must load late, or "
        "name it in bundling/. List it in LEFT_OUT only if the app never runs it."
    )
