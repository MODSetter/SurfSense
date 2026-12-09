import pytest

from modules.documents.web_sources.youtube_reading.spoken_language import (
    spoken_language,
)

pytestmark = pytest.mark.unit


def audio(track_id: str, *, default: bool = False, dubbed: bool = False) -> dict:
    """An audio format as the player's answer lists it."""
    track = {"id": track_id, "audioIsDefault": default}
    if dubbed:
        track["isAutoDubbed"] = True
    return {"itag": 140, "audioTrack": track}


def player(*formats: dict) -> dict:
    """The player's answer, its video format first."""
    return {"streamingData": {"adaptiveFormats": [{"itag": 137}, *formats]}}


def test_the_audio_youtube_did_not_dub_is_the_spoken_language() -> None:
    """A dubbed video lists its dubs first, in alphabetical order."""
    answer = player(
        audio("bn.10", dubbed=True),
        audio("de-DE.10", dubbed=True),
        audio("en-US.4", default=True),
    )

    assert spoken_language(answer) == "en"


def test_among_a_creators_own_audio_tracks_the_default_is_the_original() -> None:
    """No track is YouTube's dub, so none can be ruled out that way."""
    answer = player(audio("es.3"), audio("ko.4", default=True))

    assert spoken_language(answer) == "ko"


def test_a_video_with_one_audio_names_no_language() -> None:
    """Its formats carry no audio track at all."""
    assert spoken_language(player({"itag": 140})) is None


def test_an_answer_of_another_shape_names_no_language() -> None:
    """YouTube changes it without notice; the read goes on without it."""
    assert spoken_language({}) is None
    assert spoken_language({"streamingData": {"adaptiveFormats": "soon"}}) is None
