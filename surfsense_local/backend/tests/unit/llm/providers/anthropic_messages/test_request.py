"""A conversation becomes a Messages API request the model in question accepts.

The system prompt travels beside the turns as a cached block, the history
caches as it grows, and thinking is asked for in the one form the model takes.
"""

import base64

import pytest

from modules.llm.catalog.remote.manifest.loader import remote_lookup
from modules.llm.providers.anthropic_messages import (
    ModelRules,
    messages_request,
    rules_from,
)
from modules.llm.providers.anthropic_messages.request import DEFAULT_MAX_TOKENS
from modules.llm.providers.types import Image, Message

pytestmark = pytest.mark.unit

ADAPTIVE = ModelRules(thinking="adaptive", sampling=False, output_limit=128_000)
BUDGET = ModelRules(thinking="budget", sampling=True, output_limit=64_000)
TURNS = [
    Message("system", "Answer from the sources."),
    Message("user", "What did the report say?"),
    Message("assistant", "Revenue rose."),
    Message("user", "By how much?"),
]


def test_the_system_prompt_is_a_cached_block_beside_the_turns() -> None:
    """Instructions leave the turns, and both the prompt and the history get a breakpoint."""
    body = messages_request("claude-opus-5-5", TURNS, rules=ADAPTIVE)

    assert body["system"] == [
        {
            "type": "text",
            "text": "Answer from the sources.",
            "cache_control": {"type": "ephemeral"},
        }
    ]
    assert body["messages"] == [
        {"role": "user", "content": "What did the report say?"},
        {"role": "assistant", "content": "Revenue rose."},
        {"role": "user", "content": "By how much?"},
    ]
    # Top level, so the history's breakpoint follows the last turn.
    assert body["cache_control"] == {"type": "ephemeral"}
    assert body["stream"] is True


def test_a_conversation_without_a_system_prompt_sends_none() -> None:
    """An empty `system` list is a field the API has no use for."""
    body = messages_request("claude-opus-5-5", [Message("user", "hi")])

    assert "system" not in body


def test_images_go_ahead_of_the_words_as_base64() -> None:
    """A turn with a picture becomes blocks, the picture first."""
    turn = Message("user", "What is this?", images=(Image("image/png", b"png"),))

    body = messages_request("claude-opus-5-5", [turn])

    assert body["messages"] == [
        {
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": base64.b64encode(b"png").decode(),
                    },
                },
                {"type": "text", "text": "What is this?"},
            ],
        }
    ]


def test_a_picture_without_words_sends_no_empty_text_block() -> None:
    """The API refuses an empty text block."""
    turn = Message("user", "", images=(Image("image/png", b"png"),))

    body = messages_request("claude-opus-5-5", [turn])

    assert [part["type"] for part in body["messages"][0]["content"]] == ["image"]


def test_a_reply_is_capped_even_when_the_caller_names_no_cap() -> None:
    """The API requires `max_tokens`, and never more than the model writes."""
    assert messages_request("m", TURNS)["max_tokens"] == DEFAULT_MAX_TOKENS
    assert (
        messages_request("m", TURNS, rules=ModelRules(output_limit=8_192))["max_tokens"]
        == 8_192
    )
    assert (
        messages_request("m", TURNS, max_tokens=64, rules=ADAPTIVE)["max_tokens"] == 64
    )


def test_no_reasoning_leaves_thinking_at_the_models_default() -> None:
    """`disabled` is a 400 on Opus 5.5, so the field is left out, never sent off."""
    body = messages_request("claude-opus-5-5", TURNS, reasoning=False, rules=ADAPTIVE)

    assert "thinking" not in body


@pytest.mark.parametrize("reasoning", [None, True])
def test_an_adaptive_model_is_asked_to_show_a_summary(reasoning: bool | None) -> None:
    """The chat sends None when its thinking switch is on."""
    body = messages_request(
        "claude-opus-5-5", TURNS, reasoning=reasoning, rules=ADAPTIVE
    )

    assert body["thinking"] == {"type": "adaptive", "display": "summarized"}


def test_a_budget_model_thinks_inside_a_share_of_the_cap() -> None:
    """Haiku 4.5 takes a token count, a quarter of the reply's cap."""
    body = messages_request(
        "claude-haiku-4-5", TURNS, max_tokens=8_000, reasoning=True, rules=BUDGET
    )

    assert body["thinking"] == {"type": "enabled", "budget_tokens": 2_000}


def test_a_budget_model_answers_a_short_reply_without_thinking() -> None:
    """The smallest budget is 1,024 tokens and must stay below the cap."""
    body = messages_request(
        "claude-haiku-4-5", TURNS, max_tokens=64, reasoning=True, rules=BUDGET
    )

    assert "thinking" not in body


def test_a_model_that_does_not_think_is_never_asked_to() -> None:
    """A `thinking` field on such a model is a 400."""
    body = messages_request(
        "m", TURNS, reasoning=True, rules=ModelRules(thinking="none")
    )

    assert "thinking" not in body


def test_a_temperature_goes_only_where_the_model_takes_one() -> None:
    """Opus 4.7 and later fix their sampling; a budget model takes one unless it is thinking."""
    fixed = messages_request("m", TURNS, temperature=0.2, rules=ADAPTIVE)
    taken = messages_request("m", TURNS, temperature=0.2, reasoning=False, rules=BUDGET)
    thinking = messages_request(
        "m", TURNS, temperature=0.2, reasoning=True, rules=BUDGET
    )

    assert "temperature" not in fixed
    assert taken["temperature"] == 0.2
    # A thinking budget and a temperature are refused together.
    assert "temperature" not in thinking


def test_a_schema_is_sent_closed_and_the_callers_copy_is_untouched() -> None:
    """Every object, nested ones too, refuses unlisted properties."""
    schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "rows": {
                "type": "array",
                "items": {"type": "object", "properties": {"n": {"type": "integer"}}},
            },
        },
        "required": ["title"],
    }

    body = messages_request("m", TURNS, json_schema=schema, rules=ADAPTIVE)

    sent = body["output_config"]["format"]
    assert sent["type"] == "json_schema"
    assert sent["schema"]["additionalProperties"] is False
    assert (
        sent["schema"]["properties"]["rows"]["items"]["additionalProperties"] is False
    )
    assert sent["schema"]["required"] == ["title"]
    assert "additionalProperties" not in schema


def test_a_schema_that_says_how_open_it_is_keeps_its_answer() -> None:
    """Only a schema that is silent about extra properties is closed."""
    schema = {"type": "object", "additionalProperties": {"type": "string"}}

    body = messages_request("m", TURNS, json_schema=schema)

    assert body["output_config"]["format"]["schema"] == schema


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("claude-opus-5-5", ModelRules("adaptive", False, 128_000, 1_000_000)),
        # Lists a toggle and effort levels: adaptive, not the deprecated budget.
        ("claude-sonnet-5", ModelRules("adaptive", False, 128_000, 1_000_000)),
        ("claude-haiku-4-5", ModelRules("budget", True, 64_000, 200_000)),
        # Lists effort and a budget, and refuses adaptive thinking: budget.
        ("claude-opus-4-5", ModelRules("budget", True, 64_000, 200_000)),
        # Lists the same pair, so it is asked the same way; it takes both.
        ("claude-opus-4-6", ModelRules("budget", True, 128_000, 1_000_000)),
    ],
)
def test_the_shipped_manifest_states_each_models_rules(
    model: str, expected: ModelRules
) -> None:
    """The manifest's own entries, so a refresh that changes their shape fails here."""
    entry = remote_lookup().manifest.providers["anthropic"].models[model]

    assert rules_from(entry) == expected


def test_a_model_newer_than_the_manifest_is_asked_as_the_newest_are() -> None:
    """An id the manifest lacks is a newer model, not an older one."""
    assert rules_from(None) == ModelRules("adaptive", False, None, None)
