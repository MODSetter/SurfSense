"""A refusal for a request longer than the model's context window: sent again, it is refused again."""

import httpx

# llama.cpp's type for a prompt past the window (b11050, server-common.cpp).
_LLAMACPP_TYPE = "exceed_context_size_error"
# OpenAI's code for it, which compatible servers copy.
_OPENAI_CODE = "context_length_exceeded"
# Other servers send neither, so only what they say tells it from another refusal.
_WORDINGS = (
    "exceeds the available context size",  # llama.cpp before it had a type
    "greater than the context length",  # LM Studio
    "when context the overflows",  # LM Studio, in its own spelling
    "maximum context length",  # vLLM, Ollama's MLX runner, OpenRouter
    "context length is only",  # vLLM
    "longer than the maximum model length",  # vLLM
    "exceeded max context length",  # Ollama
)


class ContextOverflowError(httpx.HTTPStatusError):
    """A model refused a request longer than its window."""


def refuses_as_too_long(response: httpx.Response) -> bool:
    """Whether a refusal's body says the request was longer than the window.

    The provider read the body once already, for its message, so this reads the
    cached content; an unread or non-JSON body is not this refusal.
    """
    try:
        payload = response.json()
    except (httpx.HTTPError, httpx.ResponseNotRead, ValueError):
        return False
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, str):  # LM Studio's is the message itself.
        return says_too_long(error)
    if not isinstance(error, dict):
        return False
    return (
        error.get("type") == _LLAMACPP_TYPE
        or error.get("code") == _OPENAI_CODE
        or says_too_long(error.get("message"))
    )


def says_too_long(said: object) -> bool:
    """Whether a refusal's words say so, from a body or from inside a stream."""
    return isinstance(said, str) and any(
        wording in said.casefold() for wording in _WORDINGS
    )
