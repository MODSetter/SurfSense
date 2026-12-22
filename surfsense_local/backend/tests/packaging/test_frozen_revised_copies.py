"""The frozen backend edits a copy of a Word, an Excel and a PowerPoint file.

An engine loads only when a file of its format is edited, so a bundle without one
starts, passes every other check and fails the user's first edit.
"""

import json
import sys
from pathlib import Path

import pytest

from frozen_entry import API_ABSENT_MODULES
from tests.packaging.frozen_backend import frozen_backend
from worker.document_script.run import run_document_script

pytestmark = pytest.mark.packaging

EDIT_ONE_OF_EACH = r"""
import json, os
from pathlib import Path

import docx, openpyxl, pptx

from modules.artifacts.revised_copies.engines import apply_operations

document = docx.Document()
document.add_paragraph("Payment is due within 30 days.")
document.save("before.docx")
book = openpyxl.Workbook()
book.active.title = "Pricing"
book.active["B2"] = 12000
book.save("before.xlsx")
deck = pptx.Presentation()
deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = "Pricing"
deck.save("before.pptx")

for format, edit in {
    "docx": {"op": "replace_text", "quote": "30 days", "text": "45 days"},
    "xlsx": {"op": "set_cell", "sheet": "Pricing", "cell": "B2", "value": 15000},
    "pptx": {"op": "replace_text", "slide": 1, "quote": "Pricing", "text": "Costs"},
}.items():
    apply_operations(
        format, Path(f"before.{format}"), [edit], Path(f"after.{format}")
    )
Path(os.environ["OUTPUT_PATH"]).write_text(json.dumps({
    "docx": docx.Document("after.docx").element.xpath("//w:ins//w:t/text()"),
    "xlsx": openpyxl.load_workbook("after.xlsx")["Pricing"]["B2"].value,
    "pptx": pptx.Presentation("after.pptx").slides[0].shapes.title.text,
}))
"""


@pytest.fixture(scope="module")
def frozen(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The backend frozen once for this module."""
    return frozen_backend(tmp_path_factory.mktemp("frozen-backend"))


def test_the_frozen_worker_edits_each_format(
    frozen: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run as a script, in the binary whose Studio worker writes the copies."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(frozen))

    result = run_document_script(
        EDIT_ONE_OF_EACH, output_name="edited.json", images={}, timeout_seconds=600
    )

    assert result.ok, result.traceback_tail
    assert json.loads(result.output or b"{}") == {
        # The tracked insertion: only the part of "30 days" that changed.
        "docx": ["45"],
        "xlsx": 15000,
        "pptx": "Costs",
    }


def test_the_api_role_is_denied_no_engine(frozen: Path) -> None:
    """The API checks each edit on a scratch copy before the worker writes it."""
    hidden = (frozen.parent / "_internal" / API_ABSENT_MODULES).read_text().split()

    assert [name for name in hidden if "revised_copies" in name] == []
