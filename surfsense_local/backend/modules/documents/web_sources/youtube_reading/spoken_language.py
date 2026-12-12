"""The language a video was recorded in, from the audio tracks in the player's answer.

YouTube dubs a video into other languages and generates a caption track per dub,
so the track list alone cannot say which language was spoken.
"""

from typing import Any


def spoken_language(player: dict[str, Any]) -> str | None:
    """None for a video with one audio, whose formats name no track."""
    try:
        formats = player["streamingData"]["adaptiveFormats"]
        tracks = [f["audioTrack"] for f in formats if "audioTrack" in f]
        own = [t for t in tracks if not t.get("isAutoDubbed")]
        original = next((t for t in own if t.get("audioIsDefault")), None)
        if original is None:
            original = own[0]
        # `en-US.4`: the language, then YouTube's number for the track.
        return str(original["id"]).split(".", 1)[0].split("-", 1)[0].lower() or None
    except (KeyError, IndexError, TypeError, AttributeError):
        return None
