"""What a chart shows, read off its figure: a PNG gives neither text nor places."""

from io import BytesIO
from xml.etree import ElementTree

import matplotlib
import pytest
from matplotlib.figure import Figure


class CapturedChart:
    """The last figure a builder saved, its texts as drawn."""

    def __init__(self) -> None:
        self.texts: list[str] = []
        self.figure: Figure | None = None

    def places(self) -> set[float]:
        """Where the chart's points or bars stand along the x axis."""
        assert self.figure is not None
        axes = self.figure.axes[0]
        bars = [round(bar.get_x(), 3) for bar in axes.patches]
        return {*bars, *(float(x) for line in axes.lines for x in line.get_xdata())}


def capture_chart(monkeypatch: pytest.MonkeyPatch) -> CapturedChart:
    """Records what the next charts show while they are still saved as usual."""
    captured = CapturedChart()
    save = Figure.savefig

    def saving(figure: Figure, *args, **kwargs) -> None:
        save(figure, *args, **kwargs)
        svg = BytesIO()
        with matplotlib.rc_context({"svg.fonttype": "none"}):
            save(figure, svg, format="svg")
        captured.figure = figure
        captured.texts = [
            "".join(text.itertext())
            for text in ElementTree.fromstring(svg.getvalue()).iter(
                "{http://www.w3.org/2000/svg}text"
            )
        ]

    monkeypatch.setattr(Figure, "savefig", saving)
    return captured
