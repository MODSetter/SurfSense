"""The podcast pipeline: a reviewed brief becomes an outline, then segments."""

import io
import time
import wave
from collections.abc import AsyncIterator
from types import SimpleNamespace

import pytest

from modules.artifacts.podcast.brief import Duration, PodcastBrief, Role, Speaker, Style
from modules.llm.profile import Tier
from modules.llm.providers.protocols import SpokenTurn, SynthesizedAudio
from modules.llm.providers.types import Message
from modules.llm.resolution import ResolvedGeneration
from modules.llm.voices.voice import Voice
from worker.studio.media.audio.podcast import draft, outline, pipeline
from worker.studio.shared import generate
from worker.studio.shared.artifact import Source

pytestmark = pytest.mark.unit

MODEL = ResolvedGeneration(
    type("Selection", (), {"name": "qwen3:8b", "tier": Tier.CAPABLE})(), None
)

BRIEF = PodcastBrief(
    language="pt-BR",
    style=Style.INTERVIEW,
    duration=Duration.STANDARD,
    speakers=[
        Speaker(name="Sam", role="host", voice="pm_alex"),
        Speaker(name="Lee", role="expert", voice="pf_dora"),
    ],
)


def test_the_outline_prompt_is_sized_to_the_preset_and_names_the_cast() -> None:
    """Standard is 8 minutes: about 1200 words in about 5 segments."""
    prompt = outline.prompt(Tier.CAPABLE, BRIEF, "the risks")

    assert "1200 words" in prompt
    assert "5 segments" in prompt
    assert "pt-BR" in prompt and "interview" in prompt
    assert "1. Sam (host)" in prompt and "2. Lee (expert)" in prompt
    assert "the risks" in prompt


def test_segments_are_kept_in_order_and_sized_when_the_model_forgets() -> None:
    """Titles are required; missing target words get an even share of the total."""
    raw = (
        '{"title": "Saturn", "segments": [{"title": "Opening", "talking_points": '
        '["hello"]}, {"talking_points": ["no title"]}, '
        '{"title": "Close", "target_words": 200}]}'
    )
    planned = outline.parse(raw, BRIEF)

    assert planned.title == "Saturn"
    assert [segment.title for segment in planned.segments] == ["Opening", "Close"]
    assert planned.segments[0].talking_points == ["hello"]
    assert planned.segments[0].target_words == 600
    assert planned.segments[1].target_words == 200
    assert outline.parse('{"segments": [{"title": "x"}]}', BRIEF).title == "Podcast"


def test_an_outline_without_segments_is_an_error() -> None:
    """Nothing to draft is a failure the user reads, not an empty episode."""
    with pytest.raises(ValueError, match="outline"):
        outline.parse('{"segments": []}', BRIEF)


SEGMENTS = [
    outline.Segment("Opening", ["say hi"], 100),
    outline.Segment("Rings", ["Galileo, 1610"], 300),
]


def test_the_segment_prompt_places_the_beat_and_continues_from_the_recap() -> None:
    """The model knows where it is in the episode and what was just said."""
    opening = draft.prompt(Tier.CAPABLE, BRIEF, SEGMENTS[0], 1, 2, None)
    assert "segment 1 of 2" in opening
    assert "opening segment" in opening
    assert "- say hi" in opening and "about 100 words" in opening

    middle = draft.prompt(Tier.CAPABLE, BRIEF, SEGMENTS[1], 2, 2, "Sam: Welcome.")
    assert "Sam: Welcome." in middle and "do not repeat" in middle
    assert "1. Sam (host)" in middle and "pt-BR" in middle


def test_turns_are_attributed_by_slot_or_name_and_strangers_are_dropped() -> None:
    """Small models answer with a number, a numeric string or the name; all map
    to a cast member. A line for nobody in the cast is left out."""
    raw = (
        '{"turns": [{"speaker": 1, "text": "Hi."}, {"speaker": "2", "text": "Hello."}, '
        '{"speaker": "lee", "text": "Again."}, {"speaker": 7, "text": "Who?"}, '
        '{"speaker": 1, "text": ""}]}'
    )
    turns = draft.parse(raw, BRIEF)
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "Hi."),
        (2, "Hello."),
        (2, "Again."),
    ]
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse('{"turns": [{"speaker": 9, "text": "x"}]}', BRIEF)


def test_dialogue_in_plain_text_survives_a_non_json_reply() -> None:
    """Markdown dialogue from a small model voices instead of failing the segment."""
    turns = draft.parse("**Sam:** Hi there.\nLee: Hello back.", BRIEF)
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "Hi there."),
        (2, "Hello back."),
    ]


def test_salvage_keeps_continuation_lines_with_their_speaker() -> None:
    """Wrapped dialogue is rejoined, not truncated at the first line break."""
    turns = draft.parse(
        "Sam: The result is\nnot statistically significant.\nLee: Agreed.", BRIEF
    )
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "The result is not statistically significant."),
        (2, "Agreed."),
    ]


def test_salvage_accepts_emphasis_closing_before_the_colon() -> None:
    """`**Sam**: Hi.` matches as well as `**Sam:** Hi.` in the same reply."""
    turns = draft.parse("**Sam**: Hi.\nLee: Hello.", BRIEF)
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "Hi."),
        (2, "Hello."),
    ]


def test_salvage_switches_on_bare_headers() -> None:
    """A header with no inline text switches speaker for the lines after it."""
    turns = draft.parse("Sam: Hi.\nLee:\nHello.\nSam: Next.", BRIEF)
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "Hi."),
        (2, "Hello."),
        (1, "Next."),
    ]


def test_salvage_switches_on_formatted_bare_headers() -> None:
    """`**Lee:**` switches speaker too; its asterisks are not dialogue text."""
    turns = draft.parse("Sam: Hi.\n**Lee:**\nHello.\nSam: Next.", BRIEF)
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "Hi."),
        (2, "Hello."),
        (1, "Next."),
    ]


def test_salvage_keeps_colon_continuation_prose() -> None:
    """A lowercase wrapped line containing a colon stays with its speaker."""
    turns = draft.parse(
        "Sam: The result is\nnot statistically significant: it is only noise.\nLee: Agreed.",
        BRIEF,
    )
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "The result is not statistically significant: it is only noise."),
        (2, "Agreed."),
    ]


def test_salvage_rejects_unknown_speakers() -> None:
    """A speaker outside the cast rejects recovery so the repair retry runs."""
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse("Sam: Hi.\nÉmile: Outside cast.\nLee: Bye.", BRIEF)


def test_salvage_rejects_unknown_speakers_beyond_latin1() -> None:
    """Cyrillic labels reject too; uppercase is a Unicode property, not a range."""
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse("Sam: Hi.\nМария:Привет.\nLee: Bye.", BRIEF)  # noqa: RUF001


def test_salvage_rejects_unknown_speakers_in_greek() -> None:
    """Greek capitals reject like Cyrillic ones: the check is Unicode case."""
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse("Sam: Hi.\nΓιάννης: Outside cast.\nLee: Bye.", BRIEF)  # noqa: RUF001


def test_salvage_ignores_code_fences() -> None:
    """Fence delimiters (backtick or tilde) never reach a turn."""
    turns = draft.parse("```\nSam: Hi.\nLee: Hello.\n```", BRIEF)
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "Hi."),
        (2, "Hello."),
    ]
    turns = draft.parse("~~~\nSam: Hi.\nLee: Hello.\n~~~", BRIEF)
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "Hi."),
        (2, "Hello."),
    ]


def test_salvage_rejects_json_fragments() -> None:
    """A reply that is a broken JSON object rejects; its closing tokens are not dialogue."""
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse('{"turns": [\nSam: Hi.\nLee: Hello.\n]}', BRIEF)
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse('Sam: Hi.\n"turns": [\n{"speaker": "Lee", "text": "Hello."}', BRIEF)


def test_salvage_keeps_bracketed_cues_and_names() -> None:
    """A bracketed cue is not JSON, and a bracketed roster name is a header."""
    turns = draft.parse("[Intro music]\nSam: Hi.\nLee: Hello.", BRIEF)
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "Hi."),
        (2, "Hello."),
    ]
    turns = draft.parse("[Sam]: Hi.", BRIEF)
    assert [(turn.speaker, turn.text) for turn in turns] == [(1, "Hi.")]


def test_salvage_prefers_literal_names_over_bracket_aliases() -> None:
    """With [Sam] and Sam both on the roster, [Sam]: maps to [Sam], not Sam."""
    turns = draft._salvage("Lee: Intro.\n[Sam]: Hi.", BRIEF, {"[sam]": 1, "sam": 2, "lee": 3})
    assert [(turn.speaker, turn.text) for turn in turns] == [(3, "Intro."), (1, "Hi.")]


def test_salvage_prefers_literal_names_over_emphasis() -> None:
    """With *Sam and Sam both on the roster, *Sam: maps to *Sam, not Sam."""
    turns = draft._salvage("*Sam: Hi.", BRIEF, {"*sam": 1, "sam": 2})
    assert [(turn.speaker, turn.text) for turn in turns] == [(1, "Hi.")]


def test_salvage_stays_fast_on_long_leading_whitespace() -> None:
    """Speaker detection runs on the stripped line, so indentation cannot go quadratic."""
    started = time.monotonic()
    draft.parse("Sam: Hi.\n" + " " * 2000 + "Lee: Bye.", BRIEF)
    draft.parse("Sam: Hi.\nx" + " " * 4000 + "x\nLee: Bye.", BRIEF)
    draft.parse("Sam: Hi.\nx" + " " * 4000 + "x: tail\nLee: Bye.", BRIEF)
    assert time.monotonic() - started < 2


def test_salvage_rejects_json_text_after_a_roster_header() -> None:
    """`Sam: {"text": ...}` is JSON markup, not dialogue; the repair retry runs."""
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse('Sam: {"text": "Hello."}', BRIEF)


def test_salvage_fence_must_close_with_the_same_marker() -> None:
    """A shorter fence inside a longer one neither closes it nor drops wrapped lines."""
    turns = draft.parse(
        "````\nSam: The result is\n```\nnot statistically significant.\nLee: Agreed.\n````",
        BRIEF,
    )
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "The result is not statistically significant."),
        (2, "Agreed."),
    ]


def test_salvage_recovers_quoted_roster_names_before_the_json_guard() -> None:
    """A roster name containing quotes is a header, not a JSON key line."""
    turns = draft._salvage('"Sam": Hi.', BRIEF, {'"sam"': 1})
    assert [(turn.speaker, turn.text) for turn in turns] == [(1, "Hi.")]


def test_salvage_skips_emphasis_fragments() -> None:
    """A line of only asterisks is markdown noise, not continuation text."""
    turns = draft.parse("Sam: Hi.\n**\nLee: Hello.\n**", BRIEF)
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "Hi."),
        (2, "Hello."),
    ]


def test_salvage_drops_commentary_after_a_closed_fence() -> None:
    """Text after the closing fence is not appended to the last speaker."""
    turns = draft.parse(
        "~~~\nSam: Hi.\nLee: Hello.\n~~~\nLet me know if you want changes.", BRIEF
    )
    assert [(turn.speaker, turn.text) for turn in turns] == [
        (1, "Hi."),
        (2, "Hello."),
    ]


def test_salvage_rejects_long_unknown_speakers() -> None:
    """A label past the brief's 40-char limit rejects instead of merging into the prior turn."""
    label = "Professor Maximilian Alexander Montgomery III"
    assert len(label) > 40
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse(f"Sam: Hi.\n{label}: Hello.\nLee: Bye.", BRIEF)


def test_salvage_rejects_capitalized_labels_of_any_length() -> None:
    """There is no length cap: a capitalized label past 200 chars still rejects."""
    label = "Dr " + "Very " * 60 + "Long"
    assert len(label) > 200
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse(f"Sam: Hi.\n{label}: Hello.\nLee: Bye.", BRIEF)


def test_salvage_rejects_multiword_unknown_speakers() -> None:
    """The brief permits multiword names, so word count cannot exempt a label."""
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse("Sam: Hi.\nMary Ann Van Buren: Hello.\nLee: Bye.", BRIEF)


def test_salvage_rejects_unknown_speakers_in_caseless_scripts() -> None:
    """Caseless labels, one word or several, are headers, not English prose."""
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse("Sam: Hi.\n李:你好.\nLee: Bye.", BRIEF)
    with pytest.raises(ValueError, match="dialogue"):
        draft.parse("Sam: Hi.\nשלום עולם: מה שלומך.\nLee: Bye.", BRIEF)  # noqa: RUF001


def test_salvage_never_raises_on_casefold_mismatch() -> None:
    """A name that matches case-insensitively but folds to no roster key rejects, not KeyError."""
    assert draft._salvage("SILA: Hi.", BRIEF, {"sıla": 1}) == []  # noqa: RUF001


def test_salvage_matches_full_roster_names() -> None:
    """Names the brief permits (up to 40 chars) match in full, not a 30-char grammar."""
    brief = PodcastBrief(
        language="en-US",
        speakers=[
            Speaker(
                name="Professor Alexandra Montgomery Jr",
                role=Role.HOST,
                voice="pm_alex",
            ),
            Speaker(name="Lee", role=Role.EXPERT, voice="pf_dora"),
        ],
    )
    turns = draft.parse("Professor Alexandra Montgomery Jr: Hello there.", brief)
    assert [(turn.speaker, turn.text) for turn in turns] == [(1, "Hello there.")]


def test_the_recap_is_the_tail_of_the_dialogue_by_name() -> None:
    """Continuity costs at most RECAP_CHARS of context per segment."""
    assert draft.recap([], BRIEF) is None
    turns = [draft.Turn(1, "a" * 700), draft.Turn(2, "b" * 700)]
    text = draft.recap(turns, BRIEF)
    assert text is not None
    assert len(text) == draft.RECAP_CHARS
    assert text.endswith("Lee: " + "b" * 700)


def test_a_broken_reply_is_retried_once_then_reported_by_segment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bad replies are retried twice; a third failure reports the segment."""
    replies = iter(
        ["not json", '{"turns": [{"speaker": 1, "text": "Hi."}]}', "no", "no", "no"]
    )
    prompts: list[str | None] = []
    repairs: list[generate.Repair | None] = []

    def fake_run_model(
        model: object,
        system: str,
        sources: list,
        *,
        after_sources: str | None = None,
        repair: generate.Repair | None = None,
        max_tokens: int | None = None,
    ) -> str:
        prompts.append(after_sources)
        repairs.append(repair)
        return next(replies)

    monkeypatch.setattr("worker.studio.shared.generate.run_model", fake_run_model)

    with pytest.raises(ValueError, match="Segment 2 of 2 could not be drafted"):
        draft.draft(MODEL, BRIEF, SEGMENTS, [])

    assert len(prompts) == 5
    # The nudge rides a repair turn carrying the bad reply, not the prompt, so
    # "your previous reply" refers to something the model was actually shown.
    assert repairs[0] is None
    assert repairs[1] is not None
    assert repairs[1].reply == "not json"
    assert "not valid JSON" in repairs[1].instruction
    assert "not valid JSON" not in prompts[1]
    assert "Sam: Hi." in prompts[2]


def test_each_segment_is_capped_by_its_target_words_or_a_planned_segment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Uncapped, Qwen3 1.7B looped on a 225-word segment for 283 s, to the end of
    its 40,960-token window, and the retry replaying that reply could not fit.
    Its outline also gave a segment 20 words, then its draft wrote past them:
    capped at 240 tokens, both replies ended mid-JSON."""
    replies = iter(["not json", *['{"turns": [{"speaker": 1, "text": "Hi."}]}'] * 2])
    caps: list[int | None] = []

    def fake_run_model(
        model: object,
        system: str,
        sources: list,
        *,
        after_sources: str | None = None,
        repair: generate.Repair | None = None,
        max_tokens: int | None = None,
    ) -> str:
        caps.append(max_tokens)
        return next(replies)

    monkeypatch.setattr("worker.studio.shared.generate.run_model", fake_run_model)

    draft.draft(MODEL, BRIEF, SEGMENTS, [])

    # The 100-word opening and its retry at a 250-word segment's, then the 300-word one.
    assert caps == [3000, 3000, 3600]


class RecordingGenerator:
    """A Generator that answers every call with one segment and keeps each request."""

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.requests: list[list[Message]] = []
        self.conversations: list[str | None] = []

    async def chat(
        self,
        model: str,
        messages: list[Message],
        *,
        conversation: str | None = None,
        **_: object,
    ) -> AsyncIterator[str]:
        """Keep what was asked, then answer with the one reply."""
        self.requests.append(messages)
        self.conversations.append(conversation)
        yield self.reply


def test_every_segment_reads_the_same_sources_before_what_is_its_own() -> None:
    """The runtime reuses a prompt only up to its first changed token. Measured on
    Qwen3 1.7B: with the segment's instructions first, each of four segments
    re-read about 6,200 tokens of sources; after them, about 230."""
    recorder = RecordingGenerator('{"turns": [{"speaker": 1, "text": "Hi."}]}')
    selection = SimpleNamespace(provider="llamacpp", name="qwen3", tier=Tier.CAPABLE)
    sources = [Source(1, "Saturn notes", "Galileo saw the rings in 1610.")]

    draft.draft(ResolvedGeneration(selection, recorder), BRIEF, SEGMENTS, sources)

    (first_system, first_user), (second_system, second_user) = recorder.requests
    assert first_system == second_system
    assert "segment 1 of 2" not in first_system.content
    grounding = "# Saturn notes\n\nGalileo saw the rings in 1610."
    assert first_user.content.startswith(grounding)
    assert second_user.content.startswith(grounding)
    assert "segment 1 of 2" in first_user.content
    assert "segment 2 of 2" in second_user.content
    # One key for calls that share their start, so an endpoint routing by it
    # sends every segment to the machine that cached the sources.
    first_key, second_key = recorder.conversations
    assert first_key is not None and first_key == second_key


class FakeVoice:
    """A TextToSpeech that records what it was asked to say."""

    def __init__(self, content: bytes = b"RIFFfake", media_type: str = "audio/wav"):
        self.turns: list[SpokenTurn] = []
        self.language: str | None = None
        self.content = content
        self.media_type = media_type

    def voices(self) -> list[Voice]:
        return [
            Voice("pm_alex", "Alex", "male", ("pt-BR",)),
            Voice("pf_dora", "Dora", "female", ("pt-BR",)),
        ]

    async def check_memory(self) -> None:
        pass

    async def synthesize(
        self, turns: list[SpokenTurn], language: str
    ) -> SynthesizedAudio:
        self.turns = turns
        self.language = language
        return SynthesizedAudio(self.content, self.media_type)


def _episode(
    monkeypatch: pytest.MonkeyPatch, *replies: str, voice: FakeVoice | None = None
) -> tuple[FakeVoice, list]:
    voice = voice or FakeVoice()
    queue = iter(replies)
    prompts: list[str] = []

    def fake_run_model(
        model: object,
        system: str,
        sources: list,
        *,
        after_sources: str | None = None,
        max_tokens: int | None = None,
    ) -> str:
        prompts.append(system)
        return next(queue)

    monkeypatch.setattr("worker.studio.shared.generate.run_model", fake_run_model)
    return voice, prompts


def test_an_episode_is_planned_then_drafted_per_segment_then_voiced_per_speaker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One outline call, one call per segment; each line is voiced by its speaker's
    chosen voice; the transcript names the speakers and is the searchable body."""
    voice, prompts = _episode(
        monkeypatch,
        '{"title": "Saturn Rings", "segments": [{"title": "Open"}, {"title": "Close"}]}',
        '{"turns": [{"speaker": 1, "text": "Welcome."}]}',
        '{"turns": [{"speaker": 2, "text": "Goodbye."}]}',
    )

    built = pipeline.render(
        MODEL, voice, [], "the risks", BRIEF.model_dump(mode="json")
    )

    assert len(prompts) == 3 and "the risks" in prompts[0]
    assert [(t.voice, t.text) for t in voice.turns] == [
        ("pm_alex", "Welcome."),
        ("pf_dora", "Goodbye."),
    ]
    assert voice.language == "pt-BR"
    assert built.title == "Saturn Rings"
    assert built.primary == b"RIFFfake"
    assert built.primary_filename == "saturn-rings.wav"
    assert "**Sam:** Welcome." in built.markdown
    assert "**Lee:** Goodbye." in built.markdown


def _real_wav(seconds: float = 1.0, rate: int = 24000) -> bytes:
    """A voice's joined episode: 16-bit mono PCM."""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * int(rate * seconds))
    return out.getvalue()


def test_a_wav_episode_is_stored_as_mp3(monkeypatch: pytest.MonkeyPatch) -> None:
    """The podcast is encoded here, whichever voice made it: synthesize stays
    WAV for every other caller, such as Settings' voice check."""
    voice, _ = _episode(
        monkeypatch,
        '{"title": "Saturn Rings", "segments": [{"title": "Open"}]}',
        '{"turns": [{"speaker": 1, "text": "Hi."}, {"speaker": 2, "text": "Bye."}]}',
        voice=FakeVoice(_real_wav(), "audio/wav"),
    )

    built = pipeline.render(MODEL, voice, [], None, BRIEF.model_dump(mode="json"))

    assert (built.primary_mime, built.primary_filename) == (
        "audio/mpeg",
        "saturn-rings.mp3",
    )
    assert built.primary[0] == 0xFF and built.primary[1] & 0xE0 == 0xE0


def test_an_mp3_episode_is_named_mp3(monkeypatch: pytest.MonkeyPatch) -> None:
    """The local voice encodes MP3; the stored file says so by its name."""
    voice, _ = _episode(
        monkeypatch,
        '{"title": "Saturn Rings", "segments": [{"title": "Open"}]}',
        '{"turns": [{"speaker": 1, "text": "Hi."}, {"speaker": 2, "text": "Bye."}]}',
        voice=FakeVoice(b"\xff\xf3fake", "audio/mpeg"),
    )

    built = pipeline.render(MODEL, voice, [], None, BRIEF.model_dump(mode="json"))

    assert (built.primary_mime, built.primary_filename) == (
        "audio/mpeg",
        "saturn-rings.mp3",
    )


@pytest.mark.parametrize(
    ("speakers", "cast"),
    [
        ([("Host", "host"), ("Guest", "guest")], "_Host, Guest_"),
        ([("Priya", "host"), ("Tom", "guest")], "_Priya (host), Tom (guest)_"),
        ([("host", "host"), ("Co-host", "cohost")], "_host, Co-host_"),
        ([("Host", "guest"), ("Tom", "expert")], "_Host (guest), Tom (expert)_"),
    ],
)
def test_the_cast_line_names_a_role_only_where_the_name_does_not(
    monkeypatch: pytest.MonkeyPatch, speakers: list[tuple[str, str]], cast: str
) -> None:
    """A default name is its role; "Host (host)" says it twice."""
    voice, _ = _episode(
        monkeypatch,
        '{"title": "T", "segments": [{"title": "Only"}]}',
        '{"turns": [{"speaker": 1, "text": "Hi."}, {"speaker": 2, "text": "Bye."}]}',
    )
    brief = BRIEF.model_copy(
        update={
            "speakers": [
                Speaker(name=name, role=role, voice=f"v{slot}")
                for slot, (name, role) in enumerate(speakers)
            ]
        }
    )

    built = pipeline.render(MODEL, voice, [], None, brief.model_dump(mode="json"))

    assert built.markdown.splitlines()[2] == cast


def test_an_episode_too_short_to_voice_fails_before_synthesis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A single line is not an episode; no CPU minutes go into voicing it."""
    voice, _ = _episode(
        monkeypatch,
        '{"title": "T", "segments": [{"title": "Only"}]}',
        '{"turns": [{"speaker": 1, "text": "Hi."}]}',
    )

    with pytest.raises(ValueError, match="too short"):
        pipeline.render(MODEL, voice, [], None, BRIEF.model_dump(mode="json"))
    assert voice.turns == []
