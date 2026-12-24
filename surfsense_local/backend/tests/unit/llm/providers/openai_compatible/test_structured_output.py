"""An endpoint that refuses a JSON schema still answers.

DeepSeek's API refuses a `json_schema` request with a 400, "This response_format
type is unavailable now", Claude's OpenAI-compatible API does without `strict`,
and llama.cpp does for some templates (issue #29006). Every Studio format that
asks for JSON sends a schema, so without a fallback such a connection fails all
of them, though its model is fine.
"""

import json

import httpx
import pytest

from modules.llm.providers.openai_compatible.chat import OpenAICompatibleChatProvider
from modules.llm.providers.types import Message

pytestmark = pytest.mark.unit

SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string"}},
    "required": ["title"],
}
ANSWER = 'data: {"choices":[{"delta":{"content":"{\\"title\\": \\"T\\"}"}}]}\n\n'
REFUSAL = {"error": {"message": "This response_format type is unavailable now"}}
OTHER_STATUSES = [
    (422, {"detail": [{"loc": ["body", "response_format", "type"], "msg": "Bad"}]}),
    (500, {"error": {"message": "response_format must be text or json_object"}}),
]
TOO_LONG = [
    {"type": "exceed_context_size_error", "message": "the request exceeds the window"},
    {
        "code": "context_length_exceeded",
        "message": "the maximum context length is 8192",
    },
]


class Endpoint:
    """Records each request body and answers it with the next status in turn."""

    def __init__(self, *statuses: int, refusal: dict = REFUSAL) -> None:
        self.statuses = list(statuses)
        self.refusal = refusal
        self.bodies: list[dict] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        status = self.statuses.pop(0)
        if status == 200:
            return httpx.Response(200, text=ANSWER)
        return httpx.Response(status, json=self.refusal)

    def provider(self) -> OpenAICompatibleChatProvider:
        return OpenAICompatibleChatProvider(
            "https://api.example.com/v1",
            "key",
            transport=httpx.MockTransport(self.handle),
        )


async def ask(
    endpoint: Endpoint, schema: dict | None = SCHEMA, *, model: str = "m"
) -> str:
    """One Studio-shaped request through a client of its own, as the app sends each."""
    stream = endpoint.provider().chat(
        model,
        [Message("system", "Write a title."), Message("user", "A boat at sea.")],
        max_tokens=64,
        temperature=0.2,
        json_schema=schema,
    )
    return "".join([chunk async for chunk in stream])


async def test_a_schema_the_endpoint_refuses_is_shown_in_the_prompt() -> None:
    """The same request once more, its schema moved into the first message."""
    endpoint = Endpoint(400, 200)

    assert await ask(endpoint) == '{"title": "T"}'

    first, retry = endpoint.bodies
    assert first.pop("response_format")["json_schema"]["schema"] == SCHEMA
    system, *turns = first.pop("messages")
    shown, *same_turns = retry.pop("messages")
    assert shown["role"] == "system"
    assert shown["content"].startswith("Write a title.")
    assert json.dumps(SCHEMA) in shown["content"]
    assert json.dumps(SCHEMA) not in system["content"]
    assert (turns, first) == (same_turns, retry)


async def test_a_model_that_refused_a_schema_is_not_sent_one_again() -> None:
    """The refusal outlives the client that met it, since every call builds its own."""
    endpoint = Endpoint(400, 200, 200)
    await ask(endpoint)

    assert await ask(endpoint) == '{"title": "T"}'

    again = endpoint.bodies[2]
    assert "response_format" not in again
    assert json.dumps(SCHEMA) in again["messages"][0]["content"]


async def test_a_400_that_does_not_name_the_schema_is_not_remembered() -> None:
    """It may have been a passing fault, and held to a schema a small model fails less."""
    passing = {"error": {"message": "Provider returned error"}}
    endpoint = Endpoint(400, 200, 200, refusal=passing)
    await ask(endpoint)

    await ask(endpoint)

    assert "response_format" in endpoint.bodies[2]


async def test_another_model_there_is_still_sent_the_schema() -> None:
    """llama.cpp refuses by the model's template, so one refusal says nothing of the rest."""
    endpoint = Endpoint(400, 200, 200)
    await ask(endpoint)

    await ask(endpoint, model="other")

    assert "response_format" in endpoint.bodies[2]


@pytest.mark.parametrize("error", TOO_LONG)
async def test_a_request_too_long_for_the_window_is_not_asked_again(
    error: dict,
) -> None:
    """Showing the schema only makes it longer, so the refusal stands."""
    endpoint = Endpoint(400, refusal={"error": error})

    with pytest.raises(httpx.HTTPStatusError, match=error["message"]):
        await ask(endpoint)

    assert len(endpoint.bodies) == 1


async def test_an_endpoint_that_takes_the_schema_is_asked_once() -> None:
    """The fallback costs nothing where the schema is taken."""
    endpoint = Endpoint(200)

    assert await ask(endpoint) == '{"title": "T"}'

    assert len(endpoint.bodies) == 1
    assert "response_format" in endpoint.bodies[0]


async def test_a_400_without_a_schema_is_not_retried() -> None:
    """Nothing was asked that could be dropped, so the refusal stands."""
    endpoint = Endpoint(400)

    with pytest.raises(httpx.HTTPStatusError, match="unavailable now"):
        await ask(endpoint, schema=None)

    assert len(endpoint.bodies) == 1


@pytest.mark.parametrize(("status", "refusal"), OTHER_STATUSES)
async def test_a_refusal_with_another_status_counts_when_it_names_the_field(
    status: int, refusal: dict
) -> None:
    """A server built on FastAPI answers a type it does not know with a 422."""
    endpoint = Endpoint(status, 200, refusal=refusal)

    assert await ask(endpoint) == '{"title": "T"}'

    retry = endpoint.bodies[1]
    assert "response_format" not in retry
    assert json.dumps(SCHEMA) in retry["messages"][0]["content"]


async def test_an_outage_is_not_retried() -> None:
    """Only a refusal of the request can be answered by changing it; retrying an
    outage would hide it behind a worse answer."""
    endpoint = Endpoint(503, refusal={"error": {"message": "Overloaded"}})

    with pytest.raises(httpx.HTTPStatusError) as raised:
        await ask(endpoint)

    assert raised.value.response.status_code == 503
    assert len(endpoint.bodies) == 1


async def test_a_refusal_that_was_not_about_the_schema_is_not_remembered() -> None:
    """Refused either way, it fails after one retry, and the next call sends the schema."""
    endpoint = Endpoint(400, 400, 200)

    with pytest.raises(httpx.HTTPStatusError, match="unavailable now"):
        await ask(endpoint)
    assert len(endpoint.bodies) == 2

    await ask(endpoint)
    assert "response_format" in endpoint.bodies[2]
