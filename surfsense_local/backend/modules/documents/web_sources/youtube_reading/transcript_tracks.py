"""The one track a source keeps: the spoken language's, a person's before YouTube's own.

YouTube generates its track in the language the video speaks, so that track names
the language. Without one, the creator's default track; the list's own order is
YouTube's and says nothing about the video. Never a translation: the source holds
what was said.
"""

from collections.abc import Iterable

from youtube_transcript_api import Transcript


def chosen_track(
    tracks: Iterable[Transcript], default_language: str | None = None
) -> Transcript | None:
    tracks = list(tracks)
    generated = next((t for t in tracks if t.is_generated), None)
    written = [t for t in tracks if not t.is_generated]
    if generated is None:
        default = next(
            (t for t in written if t.language_code == default_language), None
        )
        return default or next(iter(written), None)
    spoken = _language(generated.language_code)
    return next((t for t in written if _language(t.language_code) == spoken), generated)


def _language(code: str) -> str:
    """`en-GB` and `en` are one language."""
    return code.split("-", 1)[0].lower()
