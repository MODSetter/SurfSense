"""A conversation as the body of a Messages API request.

Pure: no network and no manifest read, so every rule below is tested by
comparing dictionaries.
"""

import base64

from modules.llm.providers.anthropic_messages.rules import UNKNOWN, ModelRules
from modules.llm.providers.anthropic_messages.schema import for_messages
from modules.llm.providers.types import Message

# What a reply may ask for when the caller names no cap. The API requires one,
# and thinking is counted inside it; opencode's own cap is the same figure.
DEFAULT_MAX_TOKENS = 32_000

# The smallest thinking budget the API takes, and the share of a reply's cap a
# budget model is given to think in.
MIN_BUDGET_TOKENS = 1_024
BUDGET_SHARE = 4

# Five minutes, the API's default lifetime: a chat's next turn and a Studio
# job's next call both arrive well inside it.
_CACHED = {"type": "ephemeral"}


def messages_request(
    model: str,
    messages: list[Message],
    *,
    max_tokens: int | None = None,
    temperature: float | None = None,
    reasoning: bool | None = None,
    json_schema: dict | None = None,
    rules: ModelRules = UNKNOWN,
) -> dict[str, object]:
    """The streaming request that asks `model` to continue `messages`.

    `reasoning=False` asks for no visible thinking and nothing more: an
    adaptive model still thinks, with the trace left out, because the API has
    no off switch for it. Anything else asks for the trace.
    """
    cap = _cap(max_tokens, rules)
    body: dict[str, object] = {
        "model": model,
        "max_tokens": cap,
        "messages": [_turn(m) for m in messages if m.role != "system"],
        "stream": True,
        # The breakpoint moves to each request's last block, so a history is
        # read from cache up to the turn before this one.
        "cache_control": _CACHED,
    }
    if system := _system(messages):
        body["system"] = system
    thinking = _thinking(reasoning, cap, rules)
    if thinking is not None:
        body["thinking"] = thinking
    # A budget model refuses a temperature beside its thinking.
    budgeted = thinking is not None and thinking["type"] == "enabled"
    if temperature is not None and rules.sampling and not budgeted:
        body["temperature"] = temperature
    if json_schema is not None:
        body["output_config"] = {
            "format": {"type": "json_schema", "schema": for_messages(json_schema)}
        }
    return body


def _cap(max_tokens: int | None, rules: ModelRules) -> int:
    asked = DEFAULT_MAX_TOKENS if max_tokens is None else max_tokens
    return asked if rules.output_limit is None else min(asked, rules.output_limit)


def _system(messages: list[Message]) -> list[dict[str, object]]:
    """Every system turn as a text block, the last one closing a cached prefix.

    The Messages API takes instructions beside the conversation, not inside
    it, so a system turn is lifted out wherever it stood. Callers put theirs
    first; the breakpoint keeps it cached apart from the turns that follow.
    """
    blocks: list[dict[str, object]] = [
        {"type": "text", "text": message.content}
        for message in messages
        if message.role == "system" and message.content
    ]
    if blocks:
        blocks[-1]["cache_control"] = _CACHED
    return blocks


def _turn(message: Message) -> dict[str, object]:
    """Plain text unless the turn carries images, which go ahead of the words."""
    if not message.images:
        return {"role": message.role, "content": message.content}
    parts: list[dict[str, object]] = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": image.mime,
                "data": base64.b64encode(image.data).decode(),
            },
        }
        for image in message.images
    ]
    # The API refuses an empty text block; a picture may be sent on its own.
    if message.content:
        parts.append({"type": "text", "text": message.content})
    return {"role": message.role, "content": parts}


def _thinking(
    reasoning: bool | None, cap: int, rules: ModelRules
) -> dict[str, object] | None:
    """The `thinking` field, or None to leave the model at its default."""
    if reasoning is False or rules.thinking == "none":
        return None
    if rules.thinking == "adaptive":
        # Without `display` the blocks arrive empty and the trace shows nothing.
        return {"type": "adaptive", "display": "summarized"}
    budget = max(MIN_BUDGET_TOKENS, cap // BUDGET_SHARE)
    # The budget must leave room for an answer; a reply too short for the
    # smallest one is answered without thinking.
    if budget >= cap:
        return None
    return {"type": "enabled", "budget_tokens": budget}
