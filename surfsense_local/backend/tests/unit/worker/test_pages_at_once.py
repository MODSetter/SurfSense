"""PagesAtOnce: order is kept, and an explicit width caps concurrency."""

import threading
import time

import pytest
from PIL import Image

from worker.ingestion.scan_ocr.frames import Frame
from worker.ingestion.scan_ocr.pages_at_once import PagesAtOnce

pytestmark = pytest.mark.unit


def _frame(number: int) -> Frame:
    return Frame(number, Image.new("L", (2, 2), 255), 0.0)


def test_width_one_never_overlaps_and_preserves_order() -> None:
    """Width 1 serializes reads (Vision on macOS 27) and keeps page order."""
    active = 0
    peak = 0
    lock = threading.Lock()

    def recognise(frame: Frame) -> str:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return f"page-{frame.number}"

    reader = PagesAtOnce(recognise, "test", width=1)  # type: ignore[arg-type]
    results = list(reader.read([_frame(n) for n in (1, 2, 3, 4)]))

    assert peak == 1
    assert [done.number for done, _ in results] == [1, 2, 3, 4]
    assert [text for _, text in results] == ["page-1", "page-2", "page-3", "page-4"]
