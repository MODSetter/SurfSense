"""The languages the user reads, most preferred first, from SurfSense's setting and the OS."""

import json
from pathlib import Path

import pytest

from modules import user_languages as module
from modules.user_languages import preferred_languages

pytestmark = pytest.mark.unit


def prefer(electron_dir: Path, locale: str) -> Path:
    """Store a choice the way Settings > General does."""
    electron_dir.mkdir(exist_ok=True)
    (electron_dir / "locale-prefs.json").write_text(json.dumps({"locale": locale}))
    return electron_dir


def test_the_language_picked_in_settings_leads_the_os_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A choice made in SurfSense outranks the OS; the OS list keeps its order behind it."""
    monkeypatch.setattr(module, "system_languages", lambda: ["ar-EG", "fr_FR", "de"])

    assert preferred_languages(prefer(tmp_path / "electron", "de")) == [
        "de",
        "ar-EG",
        "fr-FR",
    ]


def test_with_system_chosen_the_os_list_alone_decides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No language is added that the user did not list, English included."""
    monkeypatch.setattr(module, "system_languages", lambda: ["ar", "fr"])

    assert preferred_languages(prefer(tmp_path / "electron", "system")) == ["ar", "fr"]


def test_an_unreadable_os_and_no_choice_give_no_languages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing is guessed."""
    monkeypatch.setattr(module, "system_languages", lambda: [])

    assert preferred_languages(tmp_path / "electron") == []
