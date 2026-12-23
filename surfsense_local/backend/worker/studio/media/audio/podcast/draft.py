import logging
import re
from dataclasses import dataclass

from modules.artifacts.podcast.brief import PodcastBrief
from modules.llm import prompting
from modules.llm.profile import Tier
from modules.llm.resolution import ResolvedGeneration
from worker.studio.media.audio.podcast.outline import WORDS_PER_SEGMENT, Segment
from worker.studio.media.audio.podcast.roster import roster
from worker.studio.shared import generate
from worker.studio.shared.artifact import Source
from worker.studio.shared.text import as_list, as_text, parse_json

logger = logging.getLogger(__name__)

# How much of the dialogue so far each segment sees, so it continues rather
# than restarts, without carrying the whole episode in every call.
RECAP_CHARS = 800
# A segment's JSON measured 2.5 tokens a word in English and 5.5 in Hindi on
# Qwen3's tokenizer; 12 lets a reply run past twice its target and stops a loop
# in seconds. The target is the outline's guess, once 20 words, so it never
# counts under a planned segment.
REPLY_TOKENS_PER_WORD = 12
_JSON_NUDGE = "Your previous reply was not valid JSON. Return only the JSON object."
# The same for every segment, so the runtime reads the sources once per episode.
# A segment's instructions follow the sources whole: split, with what it shares
# left up here, Qwen3 1.7B wrote half the dialogue in long lines.
_SCRIPTWRITER = (
    "You script natural podcast dialogue from the sources in the user's message."
)


@dataclass(frozen=True)
class Turn:
    """One spoken line, attributed to a cast slot (1-based, as the roster)."""

    speaker: int
    text: str


def draft(
    model: ResolvedGeneration,
    brief: PodcastBrief,
    segments: list[Segment],
    sources: list[Source],
) -> list[Turn]:
    """Every segment in order, each drafted with a recap of the ones before."""
    turns: list[Turn] = []
    for position, segment in enumerate(segments, start=1):
        text = prompt(
            model.tier, brief, segment, position, len(segments), recap(turns, brief)
        )
        turns.extend(
            _draft_one(
                model,
                brief,
                text,
                position,
                len(segments),
                sources,
                max_tokens=max(segment.target_words, WORDS_PER_SEGMENT)
                * REPLY_TOKENS_PER_WORD,
            )
        )
    return turns


def prompt(
    tier: Tier,
    brief: PodcastBrief,
    segment: Segment,
    position: int,
    total: int,
    recap: str | None,
) -> str:
    return prompting.load(
        __package__,
        tier,
        case="draft",
        language=brief.language,
        style=brief.style.value,
        roster=roster(brief),
        continuity=_continuity(recap),
        position=position,
        total=total,
        title=segment.title,
        points="\n".join(f"- {point}" for point in segment.talking_points),
        target_words=segment.target_words,
    )


def _continuity(recap: str | None) -> str:
    """Where the segment picks up, so the dialogue continues rather than restarts."""
    if not recap:
        return "This is the opening segment; begin the conversation naturally."
    return (
        "Recap of the conversation so far — continue from here, do not repeat it:\n"
        f"{recap}"
    )


def parse(raw: str, brief: PodcastBrief) -> list[Turn]:
    """The segment's lines, each mapped to a cast member; lines for nobody drop.

    A small local model often answers with the dialogue itself, as
    ``**Host:** ...`` lines, instead of the JSON asked for, and under
    deterministic decoding the repair retry repeats that reply byte for
    byte. Those lines are usable as they stand, so they are read directly
    when the JSON holds no turn.
    """
    by_label = _by_label(brief)
    turns = []
    try:
        entries = as_list(parse_json(raw).get("turns"))
    except ValueError:
        entries = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        slot = _slot(entry.get("speaker"), by_label, len(brief.speakers))
        text = as_text(entry.get("text"))
        if slot is not None and text:
            turns.append(Turn(slot, text))
    if not turns:
        turns = _salvage(raw, by_label)
    if not turns:
        raise ValueError("the segment came back without dialogue")
    return turns


def _by_label(brief: PodcastBrief) -> dict[str, int]:
    """Cast slots by the labels a reply may use: the name, or a lone role."""
    by_label = {
        speaker.name.lower(): slot for slot, speaker in enumerate(brief.speakers, 1)
    }
    roles: dict[str, int | None] = {}
    for slot, speaker in enumerate(brief.speakers, 1):
        for label in {
            speaker.role.value,
            speaker.role.value.replace("cohost", "co-host"),
        }:
            roles[label] = slot if label not in roles else None
    for label, slot in roles.items():
        if slot is not None:
            by_label.setdefault(label, slot)
    return by_label


# One spoken line as a model writes it without JSON: an optional bullet or
# quote mark, the speaker's label in optional bold, a colon, the line.
_SPOKEN_LINE = re.compile(
    r"^\s*(?:[-*>]\s*)?(\*{0,2})([^:*\uff1a\n]{1,40}?)(\*{0,2})"
    r"\s*[:\uff1a]\s*\*{0,2}\s*(.*?)\s*$"
)


def _salvage(raw: str, by_label: dict[str, int]) -> list[Turn]:
    """Dialogue lines a non-JSON reply already holds, strangers dropped.

    A line with no label of its own continues the open turn, so a reply
    wrapped across lines keeps every sentence; a stranger's labelled line
    closes the turn, and its own continuations drop with it. A label alone
    on a line opens its turn for the lines that follow.
    """
    turns: list[Turn] = []
    open_turn = False
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(("```", "~~~")):
            # A fence is structure, not speech: it closes the open turn so
            # the marker and any commentary after it stay out.
            open_turn = False
            continue
        match = _SPOKEN_LINE.match(line)
        label = match.group(2).strip() if match else ""
        slot = by_label.get(label.lower()) if match else None
        if slot is not None:
            text = match.group(4).removesuffix("**").strip()
            turns.append(Turn(slot, text))
            open_turn = True
        elif match and _is_stranger_label(match, label):
            # Another speaker, not a sentence: "Narrator: ..." drops, and
            # so does what continues it.
            open_turn = False
        elif open_turn and turns:
            continuation = stripped.removeprefix(">").strip()
            last = turns[-1]
            turns[-1] = Turn(
                last.speaker,
                f"{last.text} {continuation}" if last.text else continuation,
            )
    return [turn for turn in turns if turn.text]


# Discourse prefixes a speaker uses inside their own turn, as opposed to
# a label naming a person. Case after the colon cannot separate the two
# ("Fact: The ..." continues a turn, "Narrator: meanwhile." does not),
# so the label itself has to. A multi-word prefix needs no entry here:
# it ends on a lower-case word ("Por exemplo:", "the reason is simple:"),
# where a name ends capitalised, particles aside ("Maria da Silva:").
_PROSE_PREFIXES = frozenset(
    {
        "bottom line",
        "example",
        "fact",
        "for example",
        "in short",
        "note",
        "point",
        "reason",
        "result",
        "thing",
    }
)
_NAME_PARTICLES = frozenset(
    {"al", "bin", "da", "das", "de", "den", "der", "di", "do", "dos", "la", "le", "van", "von"}
)  # fmt: skip


def _is_stranger_label(match: re.Match[str], label: str) -> bool:
    """Whether an unknown label opens somebody else's turn.

    Bold is explicit speaker formatting, so a bold stranger closes the
    turn however long the name. A plain label does too, unless it is a
    discourse prefix continuing the open turn: a known one ("Note: ...",
    "Fact: ..."), or a phrase ending on a lower-case word. A long plain
    label is a stranger only when it is name-shaped -- every word
    capitalised, particles aside -- so "Dr Maria Silva Costa:" drops
    while a wrapped sentence's long colon prefix stays in the turn.
    """
    if match.group(1) or match.group(3):
        return True
    if label.lower() in _PROSE_PREFIXES:
        return False
    words = label.split()
    if len(words) > 1 and words[-1][:1].islower():
        return False
    if len(words) > 3:
        return all(
            word[:1].isupper() or word.lower() in _NAME_PARTICLES for word in words
        )
    return True


def recap(turns: list[Turn], brief: PodcastBrief) -> str | None:
    if not turns:
        return None
    lines = "\n".join(f"{brief.speakers[t.speaker - 1].name}: {t.text}" for t in turns)
    return lines[-RECAP_CHARS:]


def _draft_one(
    model: ResolvedGeneration,
    brief: PodcastBrief,
    text: str,
    position: int,
    total: int,
    sources: list[Source],
    *,
    max_tokens: int,
) -> list[Turn]:
    reply = generate.run_model(
        model, _SCRIPTWRITER, sources, after_sources=text, max_tokens=max_tokens
    )
    try:
        return parse(reply, brief)
    except ValueError as first:
        logger.warning(
            "studio: podcast segment %s/%s: %s; retrying", position, total, first
        )
    retry = generate.run_model(
        model,
        _SCRIPTWRITER,
        sources,
        after_sources=text,
        repair=generate.Repair(reply, _JSON_NUDGE),
        max_tokens=max_tokens,
    )
    try:
        return parse(retry, brief)
    except ValueError as error:
        raise ValueError(
            f"Segment {position} of {total} could not be drafted: {error}"
        ) from error


def _slot(value: object, by_label: dict[str, int], cast: int) -> int | None:
    """Accepts the slot number, the number as text, the name, or the role."""
    text = as_text(value)
    if text.isdigit():
        slot = int(text)
        return slot if 1 <= slot <= cast else None
    return by_label.get(text.lower())
