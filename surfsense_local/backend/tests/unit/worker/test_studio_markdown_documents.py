"""Studio's Markdown spec becomes a Word file or a PDF through committed builders."""

import json
from io import BytesIO
from pathlib import Path

import docx
import pypdfium2
import pytest
from PIL import Image

from shared import pdfium
from tests.chart_capture import capture_chart
from worker.studio.office.markdown import markdown_to_pdf, markdown_to_word
from worker.studio.office.markdown.pdf_code import fitted_lines
from worker.studio.script_document.extracted_text import pdf_text, word_text

pytestmark = pytest.mark.unit

REPORT = """\
# Halvorsen Freight proposal

We propose a **two-phase** rollout, *starting in March*, as the [brief](https://example.com/brief) asks.

## Phases

- Pilot at the Oslo depot
  - Two trucks
  - One dispatcher
- Rollout to every depot

1. Sign the contract
2. Start the pilot

## Pricing

| Phase | Cost |
|---|---|
| Pilot | 12,000 |
| Rollout | 48,000 |
"""

HEADINGS_AND_CELLS = [
    "Halvorsen Freight proposal",
    "Phases",
    "Pricing",
    "Pilot at the Oslo depot",
    "Two trucks",
    "Sign the contract",
    "12,000",
    "48,000",
    "Rollout",
]

CHART = {
    "type": "bar",
    "title": "Yearly costs",
    "labels": ["2025", "2026"],
    "series": [{"name": "Cost", "values": [12000, 48000]}],
}


def _figure(tmp_path: Path) -> dict[str, Path]:
    path = tmp_path / "12-1.png"
    Image.new("RGB", (400, 200), "red").save(path)
    return {"12-1": path}


def _word(data: bytes) -> docx.document.Document:
    return docx.Document(BytesIO(data))


def _pictures(document: docx.document.Document) -> int:
    return len(document.part.package.image_parts)


def _pdf_images(data: bytes) -> int:
    with pdfium.lock:
        pdf = pypdfium2.PdfDocument(data)
        try:
            return sum(
                1
                for page in pdf
                for obj in page.get_objects()
                if obj.type == pypdfium2.raw.FPDF_PAGEOBJ_IMAGE
            )
        finally:
            pdf.close()


def _chart_block(chart: object) -> str:
    body = chart if isinstance(chart, str) else json.dumps(chart)
    return f"# Costs\n\n```chart\n{body}\n```\n"


def test_a_report_becomes_a_word_file_holding_every_heading_and_cell() -> None:
    """Headings stay headings and table cells stay cells."""
    text = word_text(markdown_to_word(REPORT, {}))

    for expected in HEADINGS_AND_CELLS:
        assert expected in text
    assert "# Halvorsen Freight proposal" in text
    assert "## Pricing" in text
    assert "Phase | Cost" in text


def test_a_report_becomes_a_pdf_holding_every_heading_and_cell() -> None:
    """The PDF's text layer holds every heading and cell."""
    data = markdown_to_pdf(REPORT, {})

    assert data.startswith(b"%PDF")
    text = pdf_text(data)
    for expected in HEADINGS_AND_CELLS:
        assert expected in text


def test_word_keeps_emphasis_lists_and_links_as_word_structure() -> None:
    """Marks become run properties, lists Word's list styles, links hyperlinks."""
    document = _word(markdown_to_word(REPORT, {}))

    runs = [run for paragraph in document.paragraphs for run in paragraph.runs]
    assert any(run.bold and run.text == "two-phase" for run in runs)
    assert any(run.italic and run.text == "starting in March" for run in runs)
    styles = {paragraph.text: paragraph.style.name for paragraph in document.paragraphs}
    assert styles["Pilot at the Oslo depot"] == "List Bullet"
    assert styles["Two trucks"] == "List Bullet 2"
    assert styles["Sign the contract"] == "List Number"
    assert "https://example.com/brief" in {
        rel.target_ref for rel in document.part.rels.values() if rel.is_external
    }
    (table,) = document.tables
    assert table.style.name == "Table Grid"


def _shown_numbers(document: docx.document.Document) -> dict[str, int]:
    """The number Word shows on each numbered paragraph.

    Word counts on through a list style's abstract list, across every w:num on
    it, unless a w:num restarts it with a startOverride.
    """
    numbering = document.part.numbering_part.element
    counts: dict[int, int] = {}
    seen: set[int] = set()
    shown: dict[str, int] = {}
    for paragraph in document.paragraphs:
        if not paragraph.style.name.startswith("List Number"):
            continue
        p_pr = paragraph._p.pPr
        num_pr = p_pr.numPr if p_pr is not None else None
        if num_pr is None:
            num_pr = paragraph.style.element.pPr.numPr
        num = numbering.num_having_numId(num_pr.numId.val)
        abstract = num.abstractNumId.val
        if num.numId not in seen:
            seen.add(num.numId)
            for override in num.lvlOverride_lst:
                if override.ilvl == 0 and override.startOverride is not None:
                    counts[abstract] = override.startOverride.val - 1
        counts[abstract] = counts.get(abstract, 0) + 1
        shown[paragraph.text] = counts[abstract]
    return shown


def test_each_numbered_list_in_word_counts_from_one() -> None:
    """A second list, top-level or nested under another item, restarts at 1 as in the PDF."""
    markdown = (
        "1. Sign the contract\n2. Start the pilot\n3. Review\n\n"
        "Then, for the rollout:\n\n"
        "1. Hire drivers\n2. Open depots\n\n"
        "- Phase one\n  1. Survey\n  2. Quote\n- Phase two\n  1. Build\n"
    )

    shown = _shown_numbers(_word(markdown_to_word(markdown, {})))

    assert shown == {
        "Sign the contract": 1,
        "Start the pilot": 2,
        "Review": 3,
        "Hire drivers": 1,
        "Open depots": 2,
        "Survey": 1,
        "Quote": 2,
        "Build": 1,
    }


def test_a_numbered_list_split_by_text_keeps_the_numbers_as_written() -> None:
    """Text, a table or a figure between two items ends a list in Markdown, so the
    next item opens a list of its own at the number it was given."""
    markdown = (
        "1. Collect\n\nFrom every depot.\n\n"
        "2. Check\n\n| Depot | Due |\n|---|---|\n| Oslo | May |\n\n"
        "3. Send\n4. Archive\n"
    )

    shown = _shown_numbers(_word(markdown_to_word(markdown, {})))
    drawn = pdf_text(markdown_to_pdf(markdown, {})).split()

    assert shown == {"Collect": 1, "Check": 2, "Send": 3, "Archive": 4}
    assert {step: drawn[drawn.index(step) - 1] for step in shown} == {
        "Collect": "1",
        "Check": "2",
        "Send": "3",
        "Archive": "4",
    }


def test_a_numbered_list_from_zero_still_shows_its_numbers() -> None:
    """ReportLab draws nothing for 0, so the PDF counts such a list from 1."""
    markdown = "0. Prepare\n1. Collect\n"

    shown = _shown_numbers(_word(markdown_to_word(markdown, {})))
    drawn = pdf_text(markdown_to_pdf(markdown, {})).split()

    assert shown == {"Prepare": 0, "Collect": 1}
    assert drawn == ["1", "Prepare", "2", "Collect"]


@pytest.mark.parametrize("markdown", ["2025. Zed\n", "99. Alpha\n100. Zed\n"])
def test_a_wide_list_number_stays_clear_of_its_text_in_the_pdf(markdown: str) -> None:
    """The widest number sets the indent, also when only a later item reaches it."""
    data = markdown_to_pdf(markdown, {})

    with pdfium.lock:
        pdf = pypdfium2.PdfDocument(data)
        try:
            page = pdf[0].get_textpage()
            text = page.get_text_range()
            word = text.rindex("Zed")
            digit = max(at for at in range(word) if text[at].isdigit())
            number_right = page.get_charbox(digit, loose=True)[2]
            text_left = page.get_charbox(word, loose=True)[0]
        finally:
            pdf.close()

    assert number_right < text_left


def test_a_list_nested_past_the_third_level_leaves_its_parents_count_alone() -> None:
    """A fourth level reuses the third level's style, but not its count."""
    markdown = (
        "1. Alpha\n"
        "   1. Bravo\n"
        "      1. Charlie\n"
        "         1. Delta\n"
        "         2. Echo\n"
        "            1. Foxtrot\n"
        "         3. Golf\n"
        "      2. Hotel\n"
        "      3. India\n"
    )

    shown = _shown_numbers(_word(markdown_to_word(markdown, {})))

    assert shown == {
        "Alpha": 1,
        "Bravo": 1,
        "Charlie": 1,
        "Delta": 1,
        "Echo": 2,
        "Foxtrot": 1,
        "Golf": 3,
        "Hotel": 2,
        "India": 3,
    }


def test_a_known_source_figure_is_placed_in_both_formats(tmp_path: Path) -> None:
    """An image: reference to a figure on the shelf places its PNG."""
    markdown = "# Logo\n\n![Halvorsen logo](image:12-1)\n"
    figures = _figure(tmp_path)

    assert _pictures(_word(markdown_to_word(markdown, figures))) == 1
    assert _pdf_images(markdown_to_pdf(markdown, figures)) == 1


def test_an_unknown_figure_becomes_its_caption_in_italics(tmp_path: Path) -> None:
    """A figure no source holds, or any other target, leaves its caption."""
    markdown = "# Logo\n\n![Halvorsen logo](image:99-4)\n\n![Remote](https://example.com/x.png)\n"
    figures = _figure(tmp_path)

    document = _word(markdown_to_word(markdown, figures))
    assert _pictures(document) == 0
    italic = [r.text for p in document.paragraphs for r in p.runs if r.italic]
    assert "Halvorsen logo" in italic
    assert "Remote" in italic

    data = markdown_to_pdf(markdown, figures)
    assert _pdf_images(data) == 0
    assert "Halvorsen logo" in pdf_text(data)


def test_a_valid_chart_block_is_drawn_as_a_picture() -> None:
    """A chart block that matches its shape is drawn, not tabulated."""
    markdown = _chart_block(CHART)

    document = _word(markdown_to_word(markdown, {}))
    assert _pictures(document) == 1
    assert not document.tables
    assert _pdf_images(markdown_to_pdf(markdown, {})) == 1


@pytest.mark.parametrize("kind", ["line", "pie"])
def test_line_and_pie_charts_are_drawn_too(kind: str) -> None:
    """Each of the three chart types draws."""
    assert (
        _pictures(_word(markdown_to_word(_chart_block({**CHART, "type": kind}), {})))
        == 1
    )


@pytest.mark.parametrize("kind", ["bar", "line", "pie"])
def test_dollar_signs_in_a_chart_are_drawn_as_written(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """matplotlib reads text between two dollar signs as a formula, and fails on some."""
    chart = capture_chart(monkeypatch)
    title = "Fees from $5% to $9"
    spec = {
        "type": kind,
        "title": title,
        "labels": ["$0-$50", "$50-$100"],
        "series": [{"name": "$1 to $2 each", "values": [12, 30]}],
    }

    markdown_to_word(_chart_block(spec), {})

    assert {title, "$0-$50", "$50-$100"} <= set(chart.texts)
    if kind != "pie":  # the one without a legend
        assert "$1 to $2 each" in chart.texts


@pytest.mark.parametrize("kind", ["bar", "line"])
def test_a_label_that_comes_twice_keeps_both_its_places(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """Quarters over two years: the second Q1 does not go back to the first."""
    chart = capture_chart(monkeypatch)
    labels = ["Q1", "Q2", "Q3", "Q4", "Q1", "Q2"]
    spec = {
        "type": kind,
        "labels": labels,
        "series": [{"name": "Sales", "values": [1, 2, 3, 4, 5, 6]}],
    }

    markdown_to_word(_chart_block(spec), {})

    assert len(chart.places()) == len(labels)
    assert [text for text in chart.texts if text.startswith("Q")] == labels


def test_a_chart_that_does_not_match_becomes_a_table_of_its_data() -> None:
    """A chart that cannot be drawn keeps its data, with a note why."""
    mismatched = {**CHART, "type": "radar"}
    markdown = _chart_block(mismatched)

    document = _word(markdown_to_word(markdown, {}))
    assert _pictures(document) == 0
    text = word_text(markdown_to_word(markdown, {}))
    assert "2025 | 12000" in text
    assert "shown as a table" in text

    pdf = pdf_text(markdown_to_pdf(markdown, {}))
    assert "48000" in pdf
    assert "shown as a table" in pdf


def test_a_chart_that_does_not_parse_still_renders_with_a_note() -> None:
    """Broken JSON does not fail the document."""
    markdown = _chart_block("{not json")

    text = word_text(markdown_to_word(markdown, {}))
    assert "could not be drawn" in text
    assert "could not be drawn" in pdf_text(markdown_to_pdf(markdown, {}))


def test_text_that_reportlab_would_read_as_markup_is_kept_as_written() -> None:
    """ReportLab's markup characters in the text are escaped."""
    markdown = "# A & B\n\nKeep <b>this</b> & that.\n"

    text = pdf_text(markdown_to_pdf(markdown, {}))

    assert "A & B" in text
    assert "Keep <b>this</b> & that." in text


def test_control_characters_a_model_wrote_do_not_break_either_builder() -> None:
    """Characters XML cannot hold are dropped; the text around them stays."""
    markdown = "# Report\x00\n\nBefore\x01 \x0bafter \ufffe end.\n"

    assert "Before after  end." in word_text(markdown_to_word(markdown, {}))
    assert "Before after" in pdf_text(markdown_to_pdf(markdown, {}))


COMMAND = (
    "docker run --rm -v /srv/data:/data -e TOKEN=abc -p 8080:8080 "
    "ghcr.io/example/exporter:1.4.2 --format parquet --out /data/out"
)


def _drawn_characters(data: bytes) -> tuple[str, float]:
    """The first page's text without its spaces, and how far right of the text
    column its last glyph ends."""
    with pdfium.lock:
        pdf = pypdfium2.PdfDocument(data)
        try:
            page = pdf[0]
            text = page.get_textpage()
            right = max(text.get_charbox(at)[2] for at in range(text.count_chars()))
            margin = 2 * 72 / 2.54
            return "".join(text.get_text_range().split()), right - (
                page.get_width() - margin
            )
        finally:
            pdf.close()


@pytest.mark.parametrize(
    ("code", "opening", "indent"),
    [
        (COMMAND, "", ""),
        (COMMAND, "1. Export\n\n", "   "),
        (COMMAND, "> - Export\n>\n", ">   "),
        ("x" * 300, "2025. Export\n\n", " " * 6),
        ("x" * 300, "1000000. Export\n\n", " " * 9),
        ("x" * 300, "", ""),
        (" " * 8 + "y" * 200, "", ""),
        # No two rows alike: with no Chinese font installed, pdfium reads a row
        # that repeats the one above it as the same text drawn twice.
        ("# " + "".join(map(chr, range(0x4E00, 0x4E00 + 160))), "", ""),
    ],
    ids=[
        "command",
        "in a list",
        "in a quoted list",
        "under a year",
        "under a wide number",
        "no spaces",
        "indented",
        "chinese",
    ],
)
def test_a_long_code_line_wraps_inside_the_pdfs_margins(
    code: str, opening: str, indent: str
) -> None:
    """ReportLab ran it off the page, and what was past the edge was lost."""
    markdown = f"{opening}{indent}```\n{indent}{code}\n{indent}```\n"

    drawn, past_margin = _drawn_characters(markdown_to_pdf(markdown, {}))

    assert past_margin <= 0
    assert "".join(code.split()) in drawn


def test_code_that_fits_keeps_its_lines() -> None:
    """Indentation and blank lines are part of the code."""
    code = "def total(rows):\n\n    return sum(rows)"

    assert fitted_lines(code, 400, "Courier", 8) == code


def _drawn_rows(data: bytes) -> int:
    """How far the text on the first page reaches down, in lines of code."""
    with pdfium.lock:
        pdf = pypdfium2.PdfDocument(data)
        try:
            text = pdf[0].get_textpage()
            boxes = [
                text.get_charbox(at, loose=True)
                for at in range(text.count_chars())
                if text.get_text_range(at, 1).strip()
            ]
            leading = 8.8
            top, bottom = max(box[1] for box in boxes), min(box[1] for box in boxes)
            return round((top - bottom) / leading) + 1
        finally:
            pdf.close()


def test_a_code_line_is_measured_in_the_font_that_draws_it() -> None:
    """Kana on another line sets the Han characters in a font with narrower
    punctuation, in which this line fits."""
    line = "\u4f8b\uff61" * 30

    # The "#" marks the first row: pdfium does not read a lone kana on a machine
    # with no Japanese font.
    assert _drawn_rows(markdown_to_pdf(f"```\n# \u3042\n{line}\n```\n", {})) == 2


def test_an_indent_wider_than_the_page_leaves_no_blank_line_in_the_pdf() -> None:
    """The text starts at the left, on the line right after the one before it."""
    markdown = f"```\nfirst\n{' ' * 120}second\n```\n"

    assert _drawn_rows(markdown_to_pdf(markdown, {})) == 2


def test_a_quote_inside_a_list_renders_in_both_formats() -> None:
    """A quote nested in a list item keeps its text in Word and in the PDF."""
    markdown = "- Point\n  > Quoted in the point\n  > - with a list\n- Next\n"

    assert "Quoted in the point" in word_text(markdown_to_word(markdown, {}))
    text = pdf_text(markdown_to_pdf(markdown, {}))
    assert "Quoted in the point" in text
    assert "with a list" in text


def test_a_table_cell_longer_than_a_page_runs_onto_the_next_page() -> None:
    """A row taller than the page is split rather than failing the PDF."""
    words = " ".join(f"word{index}" for index in range(5000))
    markdown = f"| Phase | Notes |\n|---|---|\n| Pilot | {words} |\n"

    text = pdf_text(markdown_to_pdf(markdown, {}))

    assert "word0" in text
    assert "word4999" in text


@pytest.mark.parametrize("columns", [30, 60])
def test_a_table_wider_than_the_page_keeps_every_column(columns: int) -> None:
    """Too many columns for one A4 width are set in several tables, none lost."""
    header = "| " + " | ".join(f"Col{index}" for index in range(columns)) + " |"
    rule = "|" + "---|" * columns
    row = "| " + " | ".join(f"v{index}" for index in range(columns)) + " |"

    text = pdf_text(markdown_to_pdf(f"{header}\n{rule}\n{row}\n", {}))

    for index in range(columns):
        assert f"Col{index}" in text
        assert f"v{index}" in text


def test_a_chart_with_many_series_falls_back_to_a_table_that_fits() -> None:
    """A broken chart's table with more series than the page is wide still renders."""
    chart = {
        "type": "pie",
        "labels": ["2025"],
        "series": [{"name": f"S{index}", "values": [index]} for index in range(40)],
    }

    text = pdf_text(markdown_to_pdf(_chart_block(chart), {}))

    assert "shown as a table" in text
    assert "S39" in text


@pytest.mark.parametrize(
    ("kind", "values"),
    [
        ("pie", [-1, 2]),
        ("pie", [0, 0]),
        ("bar", [1, float("nan")]),
        ("line", [1, float("inf")]),
    ],
)
def test_a_chart_matplotlib_cannot_draw_becomes_a_table(
    kind: str, values: list[float]
) -> None:
    """Negative or all-zero pie slices and non-finite numbers are tabulated."""
    chart = {
        "type": kind,
        "labels": ["a", "b"],
        "series": [{"name": "S", "values": values}],
    }
    markdown = _chart_block(json.dumps(chart))

    document = _word(markdown_to_word(markdown, {}))
    assert _pictures(document) == 0
    assert "shown as a table" in word_text(markdown_to_word(markdown, {}))
    assert "shown as a table" in pdf_text(markdown_to_pdf(markdown, {}))


def test_letters_outside_latin_1_keep_their_shapes_in_the_pdf() -> None:
    """Cyrillic, Greek and CJK text is set in a font that has its letters.

    Arabic and Hebrew get glyphs too, though still in logical order (no bidi).
    The table's cells hold two ideographs each: the CID fonts are not embedded,
    and on a computer with no CJK font pdfium reads nothing back from a run of
    one, which is the reader's gap and not the builder's.
    """
    lines = ["Привет мир", "Καλημέρα", "中文报告", "日本語のレポート", "한국어 보고서"]
    markdown = (
        "# Отчёт\n\n"
        + "\n\n".join([*lines, "مرحبا", "שלום"])
        + "\n\n| Ключ | 数值 |\n|---|---|\n| **Да** | *是的* |\n\n```\nШлюз\n```\n"
    )

    text = pdf_text(markdown_to_pdf(markdown, {}))

    assert "■" not in text
    for line in ["Отчёт", *lines, "Ключ", "数值", "Да", "是的", "Шлюз"]:
        assert line in text


def test_a_tabulated_chart_keeps_each_number_as_written() -> None:
    """The fallback table does not round 1234567 to 1.23457e+06."""
    chart = {
        "type": "radar",
        "labels": ["2025"],
        "series": [{"name": "Cost", "values": [1234567]}],
    }

    assert "2025 | 1234567" in word_text(markdown_to_word(_chart_block(chart), {}))


@pytest.mark.parametrize(
    "markdown",
    [
        "\n".join(">" * level + f" deepest{level}" for level in range(1, 31)),
        "\n".join("  " * level + f"- deepest{level + 1}" for level in range(30)),
        "\n".join("> " + "  " * level + f"- deepest{level + 1}" for level in range(30)),
    ],
    ids=["quotes", "lists", "lists-in-a-quote"],
)
def test_quotes_and_lists_nested_thirty_deep_keep_their_text(markdown: str) -> None:
    """Nothing deep is dropped, and PDF indents stop before the text has no room."""
    assert "deepest30" in word_text(markdown_to_word(markdown, {}))
    assert "deepest30" in pdf_text(markdown_to_pdf(markdown, {}))


def test_a_chart_whose_labels_the_chart_font_lacks_becomes_a_table() -> None:
    """matplotlib's font has no Chinese, so the data is tabulated, not drawn as boxes."""
    chart = {
        "type": "bar",
        "title": "销售",
        "labels": ["一月", "二月"],
        "series": [{"name": "收入", "values": [1, 2]}],
    }

    document = _word(markdown_to_word(_chart_block(chart), {}))

    assert _pictures(document) == 0
    assert "一月 | 1" in word_text(markdown_to_word(_chart_block(chart), {}))


def test_a_chart_in_cyrillic_is_still_drawn() -> None:
    """Letters matplotlib's font has draw as usual."""
    chart = {**CHART, "title": "Расходы", "labels": ["Январь", "Февраль"]}

    assert _pictures(_word(markdown_to_word(_chart_block(chart), {}))) == 1
