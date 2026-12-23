"""A Claude model answers on /v1/messages with the connection's own key.

The request is the one `messages_request` builds, a refusal that passes with
time is waited out before the reply starts, and the two questions the OpenAI
shape cannot answer (a text's token count, a model's window) are asked of the
API.
"""

import json

import httpx
import pytest

from modules.llm.providers.anthropic_messages import (
    AnthropicMessagesProvider,
    ModelRules,
    StreamedApiError,
    messages_request,
)
from modules.llm.providers.anthropic_messages.counting import TokenCounts
from modules.llm.providers.types import Delta, Message

from .sse import answer, ended, sse, started, text, thinking

pytestmark = pytest.mark.unit

BASE = "https://api.anthropic.com/v1"
TURNS = [Message("system", "Be brief."), Message("user", "hi")]
HAIKU = ModelRules(
    thinking="budget", sampling=True, output_limit=64_000, context=200_000
)


class Api:
    """Answers each request with the next reply and keeps what was asked."""

    def __init__(self, *replies: httpx.Response) -> None:
        self._replies = list(replies)
        self.seen: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        return self._replies.pop(0) if len(self._replies) > 1 else self._replies[0]


class Pauses:
    """Stands in for sleeping, so a retry's wait is read rather than waited."""

    def __init__(self) -> None:
        self.waits: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


def _provider(api: Api, **options: object) -> AnthropicMessagesProvider:
    options.setdefault("counts", TokenCounts())
    return AnthropicMessagesProvider(
        BASE, "sk-ant-test", transport=httpx.MockTransport(api), **options
    )


def _refusal(status: int, kind: str, message: str, **headers: str) -> httpx.Response:
    return httpx.Response(
        status,
        json={"type": "error", "error": {"type": kind, "message": message}},
        headers=headers,
    )


async def test_the_request_goes_to_messages_with_the_keys_own_headers() -> None:
    """The body is exactly what `messages_request` builds for these arguments."""
    api = Api(httpx.Response(200, text=answer("Hel", "lo")))

    reply = [
        delta
        async for delta in _provider(api).chat_deltas(
            "claude-opus-5-5", TURNS, max_tokens=64, reasoning=False
        )
    ]

    assert reply == [Delta("Hel"), Delta("lo")]
    request = api.seen[0]
    assert request.url == f"{BASE}/messages"
    assert request.headers["x-api-key"] == "sk-ant-test"
    assert request.headers["anthropic-version"] == "2023-06-01"
    assert "authorization" not in request.headers
    assert json.loads(request.content) == messages_request(
        "claude-opus-5-5", TURNS, max_tokens=64, reasoning=False
    )


async def test_an_address_without_the_version_reaches_the_same_endpoint() -> None:
    """A connection may have stored either spelling."""
    api = Api(httpx.Response(200, text=answer("ok")))
    provider = AnthropicMessagesProvider(
        "https://api.anthropic.com/", "k", transport=httpx.MockTransport(api)
    )

    [_ async for _ in provider.chat("claude-opus-5-5", TURNS)]

    assert api.seen[0].url == f"{BASE}/messages"


async def test_each_model_is_asked_by_its_own_rules() -> None:
    """Haiku 4.5 gets a thinking budget where Opus 5.5 gets adaptive thinking."""
    api = Api(httpx.Response(200, text=answer("ok")))
    provider = _provider(api, rules=lambda _model: HAIKU)

    [_ async for _ in provider.chat_deltas("claude-haiku-4-5", TURNS, reasoning=True)]

    body = json.loads(api.seen[0].content)
    assert body["thinking"] == {"type": "enabled", "budget_tokens": 8_000}


async def test_chat_leaves_the_thinking_out() -> None:
    """Callers of `chat` have no use for the trace."""
    body = sse(started(), thinking("Hmm."), text("Hi", index=1), *ended())
    api = Api(httpx.Response(200, text=body))

    assert [c async for c in _provider(api).chat("claude-opus-5-5", TURNS)] == ["Hi"]


async def test_a_rejected_key_fails_at_once_with_the_apis_words() -> None:
    """A 401 never passes with time, and the status reaches the classifier."""
    api = Api(_refusal(401, "authentication_error", "invalid x-api-key"))
    pauses = Pauses()

    with pytest.raises(httpx.HTTPStatusError, match="invalid x-api-key") as refused:
        [_ async for _ in _provider(api, pause=pauses).chat("claude-opus-5-5", TURNS)]

    assert refused.value.response.status_code == 401
    assert len(api.seen) == 1
    assert pauses.waits == []


async def test_an_overloaded_api_is_waited_out_before_the_reply_starts() -> None:
    """529 is Anthropic's own; the wait is what the API asks for."""
    api = Api(
        _refusal(529, "overloaded_error", "Overloaded", **{"retry-after": "3"}),
        httpx.Response(200, text=answer("ok")),
    )
    pauses = Pauses()

    reply = [
        c async for c in _provider(api, pause=pauses).chat("claude-opus-5-5", TURNS)
    ]

    assert reply == ["ok"]
    assert pauses.waits == [3.0]


def _overloaded() -> dict:
    return {
        "type": "error",
        "error": {"type": "overloaded_error", "message": "Overloaded"},
    }


async def test_an_overload_sent_before_any_text_is_waited_out() -> None:
    """The status was already 200, but nothing has been said, so it is sent again."""
    api = Api(
        httpx.Response(200, text=sse(started(), _overloaded())),
        httpx.Response(200, text=answer("ok")),
    )
    pauses = Pauses()

    reply = [
        c async for c in _provider(api, pause=pauses).chat("claude-opus-5-5", TURNS)
    ]

    assert reply == ["ok"]
    assert len(api.seen) == 2
    assert pauses.waits == [1.0]


async def test_an_overload_after_text_has_streamed_is_the_replys_failure() -> None:
    """Sending it again would say the start of the answer twice."""
    api = Api(httpx.Response(200, text=sse(started(), text("Hi"), _overloaded())))
    pauses = Pauses()
    said: list[str] = []

    with pytest.raises(StreamedApiError, match="Overloaded"):
        async for piece in _provider(api, pause=pauses).chat("claude-opus-5-5", TURNS):
            said.append(piece)

    assert said == ["Hi"]
    assert len(api.seen) == 1
    assert pauses.waits == []


async def test_a_rate_limit_that_does_not_pass_is_the_replys_failure() -> None:
    """Twice, then the person retries what is still failing."""
    api = Api(_refusal(429, "rate_limit_error", "slow down"))
    pauses = Pauses()

    with pytest.raises(httpx.HTTPStatusError, match="slow down"):
        [_ async for _ in _provider(api, pause=pauses).chat("claude-opus-5-5", TURNS)]

    assert len(api.seen) == 3
    assert pauses.waits == [1.0, 2.0]


async def test_a_texts_count_is_asked_once() -> None:
    """A history turn is priced before every reply and never changes."""
    api = Api(httpx.Response(200, json={"input_tokens": 12}))
    provider = _provider(api)

    first = await provider.token_count("claude-opus-5-5", "What did it say?")
    again = await provider.token_count("claude-opus-5-5", "What did it say?")

    assert (first, again) == (12, 12)
    assert len(api.seen) == 1
    assert api.seen[0].url == f"{BASE}/messages/count_tokens"
    assert json.loads(api.seen[0].content) == {
        "model": "claude-opus-5-5",
        "messages": [{"role": "user", "content": "What did it say?"}],
    }


async def test_a_count_that_fails_is_unknown_and_asked_again() -> None:
    """None sends the caller back to its estimate; a failure is not cached."""
    api = Api(
        _refusal(429, "rate_limit_error", "slow down"),
        httpx.Response(200, json={"input_tokens": 5}),
    )
    provider = _provider(api)

    assert await provider.token_count("claude-opus-5-5", "hello") is None
    assert await provider.token_count("claude-opus-5-5", "hello") == 5


async def test_no_text_costs_nothing_and_asks_nothing() -> None:
    """The API refuses an empty message."""
    api = Api(httpx.Response(500))

    assert await _provider(api).token_count("claude-opus-5-5", "") == 0
    assert api.seen == []


async def test_the_window_is_the_one_the_models_card_states() -> None:
    """`max_input_tokens`, from GET /v1/models/{id}."""
    api = Api(httpx.Response(200, json={"id": "m", "max_input_tokens": 1_000_000}))

    window = await _provider(api, rules=lambda _m: HAIKU).context_tokens("m")

    assert window == 1_000_000
    assert api.seen[0].url == f"{BASE}/models/m"


async def test_a_card_that_cannot_be_read_leaves_the_manifests_window() -> None:
    """And a model neither describes has no known window, which is not zero."""
    api = Api(httpx.Response(404, json={"type": "error"}))

    assert await _provider(api, rules=lambda _m: HAIKU).context_tokens("m") == 200_000
    assert await _provider(api).context_tokens("m") is None


async def test_models_are_listed_with_the_same_key() -> None:
    """Anthropic's listing has the shape the compatible client already reads."""
    api = Api(httpx.Response(200, json={"data": [{"id": "claude-opus-5-5"}]}))

    models = await _provider(api).models()

    assert [model.name for model in models] == ["claude-opus-5-5"]
    assert api.seen[0].headers["x-api-key"] == "sk-ant-test"
