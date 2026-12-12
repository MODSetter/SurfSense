"""A Messages API stream is read into answer text and thinking, and its ending is believed.

Only `message_stop` finishes a reply. A refusal and an error sent mid-stream
arrive with a 200, so the stream is the one place they can be told apart from
a short answer.
"""

import logging

import httpx
import pytest

from modules.llm.providers.anthropic_messages.errors import RefusalError
from modules.llm.providers.anthropic_messages.stream import deltas, usage_reuse
from modules.llm.providers.openai_compatible.chat import StreamedError
from modules.llm.providers.types import Delta

from .sse import answer, ended, sse, started, text, thinking

pytestmark = pytest.mark.unit


async def _read(body: str) -> list[Delta]:
    return [delta async for delta in deltas(httpx.Response(200, text=body))]


async def test_text_and_thinking_arrive_marked_apart() -> None:
    """A summarized thinking block streams ahead of the answer's own block."""
    body = sse(
        started(),
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "thinking", "thinking": ""},
        },
        thinking("Check the "),
        thinking("figures."),
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "signature_delta", "signature": "abc"},
        },
        {"type": "content_block_stop", "index": 0},
        {"type": "ping"},
        text("Revenue ", index=1),
        text("rose.", index=1),
        *ended(),
    )

    assert await _read(body) == [
        Delta("Check the ", reasoning=True),
        Delta("figures.", reasoning=True),
        Delta("Revenue "),
        Delta("rose."),
    ]


async def test_omitted_thinking_yields_nothing() -> None:
    """Without a summary the thinking block's deltas are empty strings."""
    body = sse(started(), thinking(""), text("Hi", index=1), *ended())

    assert await _read(body) == [Delta("Hi")]


async def test_a_stream_cut_before_message_stop_is_not_an_answer() -> None:
    """What arrived is still yielded, then the cut is raised."""
    seen: list[Delta] = []

    with pytest.raises(httpx.RemoteProtocolError):
        async for delta in deltas(httpx.Response(200, text=sse(started(), text("Hi")))):
            seen.append(delta)

    assert seen == [Delta("Hi")]


async def test_a_refusal_is_raised_with_its_category() -> None:
    """`stop_details` rides on the same event as the stop reason."""
    body = sse(
        started(),
        *ended("refusal", stop_details={"type": "refusal", "category": "cyber"}),
    )

    with pytest.raises(RefusalError) as refusal:
        await _read(body)

    assert refusal.value.category == "cyber"


async def test_a_refusal_without_details_has_no_category() -> None:
    """Older models send the stop reason alone."""
    with pytest.raises(RefusalError) as refusal:
        await _read(sse(started(), *ended("refusal")))

    assert refusal.value.category is None


async def test_reaching_the_token_cap_ends_the_reply_as_it_stands() -> None:
    """A truncated answer is still the answer, as on every other provider."""
    body = sse(started(), text("Half an ans"), *ended("max_tokens"))

    assert await _read(body) == [Delta("Half an ans")]


async def test_an_error_sent_mid_stream_is_raised_with_its_words() -> None:
    """An overloaded API says so in an event once the status is already 200."""
    body = sse(
        started(),
        text("Hi"),
        {
            "type": "error",
            "error": {"type": "overloaded_error", "message": "Overloaded"},
        },
    )

    with pytest.raises(StreamedError, match="Overloaded") as raised:
        await _read(body)

    # The API's own word for it, so a caller can tell busy from broken.
    assert raised.value.kind == "overloaded_error"


async def test_what_the_prompt_reused_is_logged_once_the_reply_ends(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The total is fresh, read and written tokens together."""
    body = answer("Hi", cache_read_input_tokens=900, cache_creation_input_tokens=97)

    with caplog.at_level(logging.INFO, logger="modules.llm.providers.prompt_reuse"):
        await _read(body)

    assert "claude-opus-5-5 reused 900 of 1000 prompt tokens" in caplog.text


def test_usage_without_cache_fields_reused_nothing() -> None:
    """A prompt too short to cache reports only `input_tokens`."""
    assert usage_reuse({"input_tokens": 40}) == (0, 40)
    assert usage_reuse({"output_tokens": 4}) is None
    assert usage_reuse(None) is None
