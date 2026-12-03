"""A Messages API reply as it streams: answer text, thinking, and how it ended.

The events, from Anthropic's streaming reference: `message_start` carries the
prompt's usage, each `content_block_delta` a piece of one block,
`message_delta` the stop reason, and `message_stop` ends the reply. `ping`
and block boundaries carry nothing this reads.
"""

import json
from collections.abc import AsyncIterator

import httpx

from modules.llm.providers.anthropic_messages.errors import (
    RefusalError,
    StreamedApiError,
    error_kind,
    error_message,
)
from modules.llm.providers.prompt_reuse import log_reuse
from modules.llm.providers.sse_lines import sse_lines
from modules.llm.providers.types import Delta

_REFUSAL = "refusal"


async def deltas(reply: httpx.Response) -> AsyncIterator[Delta]:
    """The reply's text as it streams, ending only on `message_stop`.

    A stream that closes without it was cut off, not finished. A refusal is
    raised at the end, after whatever the model wrote before declining.
    """
    model = ""
    stop_reason: str | None = None
    category: str | None = None
    reuse: tuple[int, int] | None = None
    async for line in sse_lines(reply):
        if not line.startswith("data:"):
            continue
        payload = line[len("data:") :].strip()
        if not payload:
            continue
        event = json.loads(payload)
        kind = event.get("type")
        if kind == "content_block_delta":
            if delta := _delta(event.get("delta")):
                yield delta
        elif kind == "message_start":
            message = event.get("message")
            if isinstance(message, dict):
                model = str(message.get("model") or "")
                reuse = usage_reuse(message.get("usage"))
        elif kind == "message_delta":
            ending = event.get("delta")
            if isinstance(ending, dict):
                stop_reason = ending.get("stop_reason") or stop_reason
                category = _category(ending.get("stop_details")) or category
        elif kind == "message_stop":
            if reuse is not None:
                log_reuse(model, reuse)
            if stop_reason == _REFUSAL:
                raise RefusalError(category)
            return
        elif kind == "error":
            # Past the first event the status is already 200, so an overloaded
            # API says so here.
            error = event.get("error")
            raise StreamedApiError(error_message(error), kind=error_kind(error))
    raise httpx.RemoteProtocolError("the reply ended before the model finished it")


def usage_reuse(usage: object) -> tuple[int, int] | None:
    """Reused and total prompt tokens from a Messages `usage`, if it says.

    Unlike OpenAI's, `input_tokens` here counts only what was neither read
    from the cache nor written to it, so the total is the three together.
    """
    if not isinstance(usage, dict):
        return None
    fresh = usage.get("input_tokens")
    if not isinstance(fresh, int):
        return None
    reused = _count(usage.get("cache_read_input_tokens"))
    written = _count(usage.get("cache_creation_input_tokens"))
    return reused, fresh + reused + written


def _delta(delta: object) -> Delta | None:
    if not isinstance(delta, dict):
        return None
    kind = delta.get("type")
    if kind == "text_delta" and (text := delta.get("text")):
        return Delta(text)
    # Empty unless the request asked for a summary; a signature is not text.
    if kind == "thinking_delta" and (thinking := delta.get("thinking")):
        return Delta(thinking, reasoning=True)
    return None


def _category(stop_details: object) -> str | None:
    category = stop_details.get("category") if isinstance(stop_details, dict) else None
    return category if isinstance(category, str) else None


def _count(value: object) -> int:
    return value if isinstance(value, int) else 0
