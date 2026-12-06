"""The one track a source keeps: the spoken language's, a person's before YouTube's own.

YouTube generates its track in the language the video speaks, so that track names
the language. Without one nothing says what was spoken: the creator's default
track, then the first language the user reads that has a track. The list's own
order is YouTube's and says nothing about the video, so it only breaks the last
tie. Never a translation: the source holds what was said.
"""

from collections.abc import Callable, Iterable, Sequence

from youtube_transcript_api import Transcript


def chosen_track(
    tracks: Iterable[Transcript],
    default_language: str | None = None,
    preferred: Callable[[], Sequence[str]] = tuple,
) -> Transcript | None:
    """`preferred` is asked only when the user's languages decide: reading them can spawn a process."""
    tracks = list(tracks)
    generated = next((t for t in tracks if t.is_generated), None)
    written = [t for t in tracks if not t.is_generated]
    if generated is None:
        return _unspoken_choice(written, default_language, preferred)
    spoken = _language(generated.language_code)
    return next((t for t in written if _language(t.language_code) == spoken), generated)


def _unspoken_choice(
    written: list[Transcript],
    default_language: str | None,
    preferred_languages: Callable[[], Sequence[str]],
) -> Transcript | None:
    default = next((t for t in written if t.language_code == default_language), None)
    if default is not None or not written:
        return default
    preferred = preferred_languages()
    for tag in preferred:
        same = [t for t in written if _language(t.language_code) == _language(tag)]
        if same:
            return _regional(
                same, [p for p in preferred if _language(p) == _language(tag)]
            )
    return next(iter(written), None)


def _regional(same: list[Transcript], tags: list[str]) -> Transcript:
    """Every region the user lists for the language, in their order, before list order.

    A base-only app choice ("de") must not hide the OS's region ("de-CH") behind it.
    """
    for tag in tags:
        exact = next((t for t in same if t.language_code.lower() == tag.lower()), None)
        if exact is not None:
            return exact
    return same[0]


def _language(code: str) -> str:
    """`en-GB` and `en` are one language."""
    return code.split("-", 1)[0].lower()
