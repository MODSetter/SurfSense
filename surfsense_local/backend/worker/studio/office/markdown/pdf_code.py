"""Code lines cut to the page: ReportLab draws preformatted text past its edge."""

from reportlab.pdfbase.pdfmetrics import stringWidth

from worker.studio.office.markdown.pdf_fonts import font_runs


def fitted_lines(code: str, width: float, font: str, size: float) -> str:
    """The code with each line wider than `width` carried on to the next, at a
    space where it has one."""
    return "\n".join(
        part for line in code.split("\n") for part in _parts(line, width, font, size)
    )


def _parts(line: str, width: float, font: str, size: float) -> list[str]:
    parts: list[str] = []
    start, space, used = 0, 0, 0.0
    widths = [
        stringWidth(character, run_font or font, size)
        for run_font, run in font_runs(line)
        for character in run
    ]
    for at, character in enumerate(line):
        # A space may hang over the edge: nothing of it shows.
        if used + widths[at] > width and at > start and character != " ":
            # Not at the indent, which would leave a blank line behind.
            cut = space if line[start:space].strip() else at
            parts.append(line[start:cut])
            start, used = cut, sum(widths[cut:at])
        used += widths[at]
        if character == " ":
            space = at + 1
    return [*parts, line[start:]]
