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
    """The segment's lines, each mapped to a cast member; lines for nobody drop."""
    by_name = {
        speaker.name.lower(): slot for slot, speaker in enumerate(brief.speakers, 1)
    }
    try:
        entries = as_list(parse_json(raw).get("turns"))
    except ValueError:
        entries = []
    turns = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        slot = _slot(entry.get("speaker"), by_name)
        text = as_text(entry.get("text"))
        if slot is not None and text:
            turns.append(Turn(slot, text))
    if not turns:
        turns = _salvage(raw, brief, by_name)
    if not turns:
        raise ValueError("the segment came back without dialogue")
    return turns


def _salvage(raw: str, brief: PodcastBrief, by_name: dict[str, int]) -> list[Turn]:
    """Dialogue lines from a reply that was not JSON, mapped by speaker name.

    Small local models often answer in markdown instead of the turns object.
    The words are usable even when the shape is not, so a segment written
    that way voices instead of failing the whole episode. Roster names
    match in full (the brief allows 40 characters, colons included) and
    emphasis may close around the colon. Wrapped lines stay with their
    speaker; a bare header switches speaker without emitting an empty
    turn. A line that looks like a speaker outside the cast makes the
    recovery ambiguous, so salvage rejects it and the repair retry runs
    instead of silently dropping dialogue.
    """
    names = sorted(by_name, key=len, reverse=True)
    if not names:
        return []
    alternation = "|".join(re.escape(name) for name in names)

    def header(text: bool) -> list[re.Pattern]:
        """Plain literal names first, then bracket and emphasis aliases, so formatting never overrides a literal name."""
        tail = r"\s*\*{0,2}\s*:\*{0,2}\s*" + (r"(.+?)\s*\**\s*$" if text else r"$")
        return [
            re.compile(r"(" + alternation + r")" + tail, re.IGNORECASE),
            re.compile(r"\[(" + alternation + r")\]" + tail, re.IGNORECASE),
            re.compile(r"\**\s*(" + alternation + r")" + tail, re.IGNORECASE),
            re.compile(r"\**\s*\[(" + alternation + r")\]" + tail, re.IGNORECASE),
        ]

    known_patterns = header(text=True)
    header_patterns = header(text=False)
    # The brief caps names at 40 characters, but a longer label still must not
    # merge into the previous turn; the rejection rules below decide.
    unknown = re.compile(r"\s*\**\s*([^\n:]{1,200}?)\s*\*{0,2}\s*:\*{0,2}(?:\s*\S.*)?$")
    # JSON structure, not a bracketed cue like [laughs] or [Intro music].
    json_like = re.compile(r'^\s*(?:\{\s*"|\[\s*[\{\]"]|"[\w ]+"\s*:)')
    entries: list[list] = []
    current: list | None = None
    fence: str | None = None
    for line in raw.splitlines():
        stripped = line.strip()
        marker = re.match(r"(`{3,}|~{3,})", stripped)
        if marker:
            run = marker.group(1)
            if fence is None:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence) and not stripped[len(run):].strip():
                fence = None
                current = None  # the active speaker does not outlive a closed fence
            continue
        if not stripped:
            continue
        if re.fullmatch(r'[\[\]{},:"]+', stripped):
            continue
        # Patterns run on the stripped line: the leading \s* would otherwise
        # backtrack quadratically on long whitespace runs.
        match = next((m for pat in header_patterns if (m := pat.match(stripped))), None)
        if match:
            slot = by_name.get(match.group(1).lower())
            if slot is None:
                return []
            current = [slot, []]
            entries.append(current)
            continue
        match = next((m for pat in known_patterns if (m := pat.match(stripped))), None)
        if match:
            slot = by_name.get(match.group(1).lower())
            if slot is None:
                return []
            text = match.group(2).strip().strip("*").strip()
            if json_like.match(text):
                return []  # JSON text after a roster header: let the repair retry run
            current = [slot, [text] if text else []]
            entries.append(current)
            continue
        if json_like.match(stripped):
            return []  # a JSON fragment, not dialogue: let the repair retry run
        if ":" in stripped:  # without a colon the pattern can only backtrack
            unknown_match = unknown.match(stripped)
            if unknown_match:
                label = unknown_match.group(1).strip().strip("*").strip()
                first_alpha = next((c for c in label if c.isalpha()), "")
                # Caseless scripts (CJK, Hebrew, Arabic) have no uppercase to
                # test; English continuation prose never contains them, so
                # their presence marks a foreign-script header.
                caseless_script = any(
                    c.isalpha() and not (c.isupper() or c.islower()) for c in label
                )
                if first_alpha.isupper() or caseless_script:
                    return []
        if current is not None:
            current[1].append(stripped)
    return [Turn(slot, " ".join(parts)) for slot, parts in entries if parts]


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
    error: ValueError | None = None
    for attempt in range(3):
        try:
            return parse(reply, brief)
        except ValueError as caught:
            error = caught
            if attempt == 2:
                break
            logger.warning(
                "studio: podcast segment %s/%s: %s; retrying", position, total, caught
            )
            reply = generate.run_model(
                model,
                _SCRIPTWRITER,
                sources,
                after_sources=text,
                repair=generate.Repair(reply, _JSON_NUDGE),
                max_tokens=max_tokens,
            )
    raise ValueError(
        f"Segment {position} of {total} could not be drafted: {error}"
    ) from error


def _slot(value: object, by_name: dict[str, int]) -> int | None:
    """Accepts the slot number, the number as text, or the speaker's name."""
    text = as_text(value)
    if text.isdigit():
        slot = int(text)
        return slot if 1 <= slot <= len(by_name) else None
    return by_name.get(text.lower())
