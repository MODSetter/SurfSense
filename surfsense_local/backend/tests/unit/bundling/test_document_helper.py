"""The frozen worker ships the documents helper as a file, which every run folder copies."""

from pathlib import Path

import pytest

from worker.document_script.run_folder import HELPER, HELPER_FONTS

pytestmark = pytest.mark.unit

BUNDLING = Path(__file__).resolve().parents[3] / "bundling"


def test_the_worker_bundles_the_helper_where_the_run_folder_copies_it_from() -> None:
    """Bytecode alone would not do: the run folder copies the source by path, and
    without it every document render in the packaged app fails."""
    inputs = (BUNDLING / "worker_inputs.py").read_text(encoding="utf-8")

    assert HELPER.is_file()
    assert '"worker" / "document_script" / "surfsense_docs.py"' in inputs
    assert HELPER.parent.as_posix().endswith("worker/document_script")


def test_the_worker_bundles_the_helpers_fonts_beside_the_pdf_builder() -> None:
    """The run folder copies them by path too, so every render needs them."""
    inputs = (BUNDLING / "worker_inputs.py").read_text(encoding="utf-8")

    assert HELPER_FONTS.is_file()
    assert (
        '"worker" / "studio" / "office" / "markdown" / "pdf_fonts.py"),\n'
        '            "worker/studio/office/markdown",'
    ) in inputs
    assert HELPER_FONTS.parent.as_posix().endswith("worker/studio/office/markdown")
