"""The caption track a video's creator set to show by default, named by its language code."""

from typing import Any


def default_caption_language(player: dict[str, Any]) -> str | None:
    """From YouTube's player answer; None when the creator set none or the shape changed."""
    try:
        renderer = player["captions"]["playerCaptionsTracklistRenderer"]
        audio = renderer["audioTracks"][renderer.get("defaultAudioTrackIndex", 0)]
        track = renderer["captionTracks"][audio["defaultCaptionTrackIndex"]]
        return track["languageCode"]
    except (KeyError, IndexError, TypeError):
        return None
