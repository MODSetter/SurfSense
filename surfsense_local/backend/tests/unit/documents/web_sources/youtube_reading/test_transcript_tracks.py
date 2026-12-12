import pytest
from youtube_transcript_api import Transcript

from modules.documents.web_sources.youtube_reading.transcript_tracks import (
    chosen_track,
)

pytestmark = pytest.mark.unit


def track(code: str, generated: bool = False) -> Transcript:
    """A caption track as the video's track list offers it."""
    return Transcript(
        None, "dQw4w9WgXcQ", f"https://t/{code}", code, code, generated, []
    )


def test_a_persons_track_in_the_spoken_language_comes_first() -> None:
    """YouTube's own track says which language is spoken; English is not assumed."""
    chosen = chosen_track([track("en"), track("fr", generated=True), track("fr-FR")])

    assert chosen is not None
    assert chosen.language_code == "fr-FR"


def test_youtubes_own_track_stands_in_for_a_persons_in_that_language() -> None:
    """A subtitle in another language is a translation, not what was said."""
    chosen = chosen_track([track("en"), track("de", generated=True)])

    assert chosen is not None
    assert chosen.language_code == "de"


def test_with_no_track_of_youtubes_own_the_first_persons_track_is_kept() -> None:
    """Nothing says which language is spoken."""
    chosen = chosen_track([track("es"), track("en")])

    assert chosen is not None
    assert chosen.language_code == "es"


def test_with_no_track_of_youtubes_own_the_creators_default_is_kept() -> None:
    """The list's order is YouTube's, not the video's; the default is the creator's pick."""
    chosen = chosen_track([track("ar"), track("en")], default_language="en")

    assert chosen is not None
    assert chosen.language_code == "en"


def test_a_default_with_no_track_in_its_language_is_passed_over() -> None:
    """A default the list does not carry says nothing."""
    chosen = chosen_track([track("ar"), track("en")], default_language="fr")

    assert chosen is not None
    assert chosen.language_code == "ar"


def test_with_no_default_the_users_languages_decide_in_their_order() -> None:
    """The first language the user reads that has a track; the list's order is passed over."""
    chosen = chosen_track(
        [track("ar"), track("de"), track("fr")], preferred=lambda: ["it", "fr", "de"]
    )

    assert chosen is not None
    assert chosen.language_code == "fr"


def test_a_users_language_takes_its_regions_track_over_another_regions() -> None:
    """`pt-BR` reads Brazil's track first, and Portugal's when there is no other."""
    tracks = [track("ar"), track("pt-PT"), track("pt-BR")]
    brazil = chosen_track(tracks, preferred=lambda: ["pt-BR"])
    portugal = chosen_track(tracks[:2], preferred=lambda: ["pt-BR"])

    assert brazil is not None and brazil.language_code == "pt-BR"
    assert portugal is not None and portugal.language_code == "pt-PT"


def test_a_region_listed_later_in_the_same_language_beats_list_order() -> None:
    """A base-only app choice ("de") does not hide the OS's region ("de-CH")."""
    chosen = chosen_track(
        [track("de-DE"), track("de-CH"), track("fr")], preferred=lambda: ["de", "de-CH"]
    )

    assert chosen is not None
    assert chosen.language_code == "de-CH"


def test_an_exact_match_for_an_earlier_tag_keeps_its_rank() -> None:
    """The earlier tag's own region wins over a later one's in the same language."""
    chosen = chosen_track(
        [track("de-CH"), track("de-DE")], preferred=lambda: ["de-DE", "de-CH"]
    )

    assert chosen is not None
    assert chosen.language_code == "de-DE"


def test_the_creators_default_outranks_the_users_languages() -> None:
    """The creator's pick says which track is the video's own."""
    chosen = chosen_track(
        [track("ar"), track("en"), track("fr")],
        default_language="en",
        preferred=lambda: ["fr"],
    )

    assert chosen is not None
    assert chosen.language_code == "en"


def test_youtubes_own_track_outranks_the_users_languages() -> None:
    """A written track in a language the user reads is a translation of what was said."""
    chosen = chosen_track(
        [track("ja", generated=True), track("en")], preferred=lambda: ["en"]
    )

    assert chosen is not None
    assert chosen.language_code == "ja"


def test_youtubes_own_track_outranks_the_default() -> None:
    """The spoken language decides; a default subtitle may be a translation."""
    chosen = chosen_track(
        [track("en"), track("fr", generated=True), track("fr-FR")],
        default_language="en",
    )

    assert chosen is not None
    assert chosen.language_code == "fr-FR"


def test_the_users_languages_are_not_read_when_something_else_decides() -> None:
    """Reading them can spawn a process on macOS; a generated track or a default needs none."""

    def unread() -> list[str]:
        raise AssertionError("the user's languages were read")

    assert chosen_track([track("ja", generated=True)], preferred=unread) is not None
    assert chosen_track([track("en")], default_language="en", preferred=unread)


def test_a_video_without_tracks_has_none() -> None:
    """No captions at all."""
    assert chosen_track([]) is None


def test_a_dubbed_videos_track_is_the_one_in_its_original_audio() -> None:
    """YouTube generates a track per dub, so the first generated one may be a dub's."""
    tracks = [track("bn", generated=True), track("en", generated=True)]

    chosen = chosen_track(tracks, spoken="en")

    assert chosen is not None
    assert chosen.language_code == "en"


def test_a_persons_track_in_the_original_audios_language_comes_first() -> None:
    """As for a video with one audio."""
    tracks = [track("bn", generated=True), track("en", generated=True), track("en-US")]

    chosen = chosen_track(tracks, spoken="en")

    assert chosen is not None
    assert chosen.language_code == "en-US"
    assert not chosen.is_generated


def test_an_original_audio_without_a_track_falls_back_to_youtubes_first() -> None:
    """Captions in another language beat no transcript."""
    chosen = chosen_track([track("de", generated=True)], spoken="en")

    assert chosen is not None
    assert chosen.language_code == "de"


def test_a_persons_track_in_the_original_audio_beats_youtubes_in_another() -> None:
    """YouTube generated a track for a dub only; the person's holds what was said."""
    chosen = chosen_track([track("en"), track("de", generated=True)], spoken="en")

    assert chosen is not None
    assert chosen.language_code == "en"


def test_the_original_audio_outranks_the_creators_default() -> None:
    """With no track of YouTube's own, the audio still says what was spoken."""
    chosen = chosen_track([track("de"), track("en")], "de", spoken="en")

    assert chosen is not None
    assert chosen.language_code == "en"
