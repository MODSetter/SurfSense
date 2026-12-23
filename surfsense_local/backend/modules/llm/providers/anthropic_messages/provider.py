import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable

import httpx

from modules.llm.connections.key_headers import key_headers
from modules.llm.providers.anthropic_messages.counting import COUNTS, TokenCounts
from modules.llm.providers.anthropic_messages.errors import StreamedApiError, refused
from modules.llm.providers.anthropic_messages.request import messages_request
from modules.llm.providers.anthropic_messages.rules import UNKNOWN, ModelRules
from modules.llm.providers.anthropic_messages.stream import deltas
from modules.llm.providers.openai_compatible.chat import (
    BETWEEN_TOKENS_SECONDS,
    FIRST_TOKEN_SECONDS,
    LISTING_TIMEOUT,
    TIMEOUT,
    OpenAICompatibleChatProvider,
)
from modules.llm.providers.openai_responses.retry import (
    MAX_RETRIES,
    RETRYABLE_STATUSES,
    retry_wait,
)
from modules.llm.providers.stream_deadline import with_deadlines
from modules.llm.providers.types import Delta, Message, Model

# 529 is Anthropic's own "overloaded", as brief as the 5xx the others send.
_RETRYABLE = RETRYABLE_STATUSES | {529}
# The same failures as an `error` event, once the status is already 200.
_RETRYABLE_EVENTS = frozenset({"overloaded_error", "rate_limit_error", "api_error"})


def api_root(base_url: str) -> str:
    """The address every Messages API path hangs from, ending in `/v1`.

    A connection may store Anthropic's address with or without the version;
    both spellings reach the same endpoint.
    """
    address = base_url.rstrip("/")
    return address if address.endswith("/v1") else f"{address}/v1"


class AnthropicMessagesProvider:
    """A Generator over Anthropic's Messages API, with a connection's own key.

    The native wire, not Anthropic's OpenAI compatibility endpoint: the prompt
    is cached, a schema is enforced, and thinking can be shown.
    """

    name = "anthropic_messages"

    def __init__(
        self,
        base_url: str,
        api_key: str | None,
        *,
        reads_images: bool = False,
        rules: Callable[[str], ModelRules] = lambda _model: UNKNOWN,
        transport: httpx.AsyncBaseTransport | None = None,
        pause: Callable[[float], Awaitable[None]] = asyncio.sleep,
        counts: TokenCounts = COUNTS,
    ) -> None:
        self._root = api_root(base_url)
        self._api_key = api_key
        # Decided by whoever resolved this connection, from the manifest.
        self._reads_images = reads_images
        # What each model accepts; the request never sends a field it refuses.
        self._rules = rules
        self._transport = transport
        # How a retry waits; a stop cancels it like any other await.
        self._pause = pause
        self._counts = counts

    def _client(self, timeout: httpx.Timeout = LISTING_TIMEOUT) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=timeout,
            headers=key_headers(self._root, self._api_key),
            transport=self._transport,
        )

    async def health(self) -> bool:
        try:
            await self.models()
        except (httpx.HTTPError, ValueError):
            return False
        return True

    async def models(self) -> list[Model]:
        """Anthropic lists its models in the shape the compatible client reads."""
        listing = OpenAICompatibleChatProvider(
            self._root, self._api_key, transport=self._transport
        )
        return await listing.models()

    async def sees_images(self, model: str) -> bool | None:
        return self._reads_images

    async def context_tokens(self, model: str) -> int | None:
        """The window the API's model card states, else the manifest's."""
        try:
            async with self._client() as client:
                reply = await client.get(f"{self._root}/models/{model}")
                reply.raise_for_status()
                window = reply.json().get("max_input_tokens")
        except (httpx.HTTPError, ValueError, AttributeError):
            window = None
        if isinstance(window, int) and window > 0:
            return window
        return self._rules(model).context

    async def token_count(self, model: str, text: str) -> int | None:
        """The text's count as one user turn, asked once per distinct text.

        A few tokens above the text alone, since the API counts a message and
        not a string; None on any failure, so the caller keeps its estimate.
        """
        if not text:
            return 0
        known = self._counts.get(model, text)
        if known is not None:
            return known
        body = {"model": model, "messages": [{"role": "user", "content": text}]}
        try:
            async with self._client() as client:
                reply = await client.post(
                    f"{self._root}/messages/count_tokens", json=body
                )
                reply.raise_for_status()
                count = reply.json().get("input_tokens")
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
        if not isinstance(count, int):
            return None
        self._counts.put(model, text, count)
        return count

    async def chat(
        self,
        model: str,
        messages: list[Message],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        reasoning: bool | None = None,
        json_schema: dict | None = None,
        conversation: str | None = None,
    ) -> AsyncIterator[str]:
        async for delta in self.chat_deltas(
            model,
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
            reasoning=reasoning,
            json_schema=json_schema,
            conversation=conversation,
        ):
            if not delta.reasoning:
                yield delta.text

    async def chat_deltas(
        self,
        model: str,
        messages: list[Message],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        reasoning: bool | None = None,
        json_schema: dict | None = None,
        conversation: str | None = None,
    ) -> AsyncIterator[Delta]:
        """`conversation` is not sent: this API caches by the prompt's own
        prefix, on whichever machine reads it, so there is nothing to route."""
        body = messages_request(
            model,
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
            reasoning=reasoning,
            json_schema=json_schema,
            rules=self._rules(model),
        )
        async for delta in with_deadlines(
            self._stream(body),
            first_item_seconds=FIRST_TOKEN_SECONDS,
            between_items_seconds=BETWEEN_TOKENS_SECONDS,
            subject="the model",
        ):
            yield delta

    async def _stream(self, body: dict[str, object]) -> AsyncIterator[Delta]:
        """The reply, after at most two brief retries of a refusal that passes.

        Only before the reply starts: once text has streamed, a failure is the
        reply's, and sending the request again would say it twice.
        """
        retries = 0
        while True:
            async with (
                self._client(TIMEOUT) as client,
                client.stream("POST", f"{self._root}/messages", json=body) as reply,
            ):
                if reply.status_code < 400:
                    began = False
                    try:
                        async for delta in deltas(reply):
                            began = True
                            yield delta
                        return
                    except StreamedApiError as failure:
                        if (
                            began
                            or failure.kind not in _RETRYABLE_EVENTS
                            or retries >= MAX_RETRIES
                        ):
                            raise
                    wait = retry_wait(reply, retries)
                else:
                    if reply.status_code not in _RETRYABLE or retries >= MAX_RETRIES:
                        raise await refused(reply)
                    wait = retry_wait(reply, retries)
            retries += 1
            await self._pause(wait)
