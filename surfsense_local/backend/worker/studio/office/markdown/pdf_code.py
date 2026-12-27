"""Code lines cut to the page: ReportLab draws preformatted text past its edge."""

from reportlab.pdfbase.pdfmetrics import stringWidth

from worker.studio.office.markdown.pdf_fonts import font_runs


def fitted_lines(code: str, width: float, font: str, size: float) -> str:
    """The code with each line wider than `width` carried on to the next, at a
    space where it has one."""
    # Measured as one text, as it is drawn: a kana anywhere in it changes the
    # font, and so the width, of the Han characters on every line.
    widths = [
        stringWidth(character, run_font or font, size)
        for run_font, run in font_runs(code)
        for character in run
    ]
    parts: list[str] = []
    start = 0
    for line in code.split("\n"):
        end = start + len(line)
        parts.extend(_parts(line, widths[start:end], width))
        start = end + 1
    return "\n".join(parts)


def _parts(line: str, widths: list[float], width: float) -> list[str]:
    parts: list[str] = []
    start, space, used = 0, 0, 0.0
    for at, character in enumerate(line):
        # A space may hang over the edge: nothing of it shows.
        if used + widths[at] > width and at > start and character != " ":
            # Not at the indent, which would leave a blank line behind.
            cut = space if line[start:space].strip() else at
            # An indent as wide as the page has no text to show: it is dropped.
            if line[start:cut].strip():
                parts.append(line[start:cut])
            start, used = cut, sum(widths[cut:at])
        used += widths[at]
        if character == " ":
            space = at + 1
    return [*parts, line[start:]]
