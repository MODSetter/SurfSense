"""Every install starts the API, and most never turn WebRouter on: it is loaded, and its
data files read, only by a search that uses it."""

import subprocess
import sys

import pytest

pytestmark = pytest.mark.unit


def test_the_api_starts_without_loading_webrouter() -> None:
    """In a fresh interpreter: this test run has imported WebRouter already."""
    loaded = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, api.main; print('web_router' in sys.modules)",
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    assert loaded.stdout.strip() == "False"
