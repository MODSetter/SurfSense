"""What a Messages API failure is, for the code that decides what to tell the user."""

import json

import httpx

MAX_ERROR_CHARS = 400


class RefusalError(Exception):
    """The model declined the request (`stop_reason: "refusal"`).

    Sent with a 200, so no status says it. `category` is the API's own word
    for why (an open set: "cyber", "bio", ...), or None when it gave none.
    The provider never answers a refusal by switching models on its own.
    """

    def __init__(self, category: str | None = None) -> None:
        self.category = category
        about = f" ({category})" if category else ""
        super().__init__(f"the model declined this request{about}")


async def refused(reply: httpx.Response) -> httpx.HTTPStatusError:
    """A refused request as httpx's own error, carrying what the API said.

    httpx's type, so the chat's status-based classification applies as it
    does to every other provider.
    """
    return httpx.HTTPStatusError(
        await _said(reply), request=reply.request, response=reply
    )


def error_message(error: object) -> str:
    """The words of an API error object: `{"type": ..., "message": ...}`."""
    message = error.get("message") if isinstance(error, dict) else None
    if isinstance(message, str) and message.strip():
        return message.strip()[:MAX_ERROR_CHARS]
    return "the model failed"


async def _said(reply: httpx.Response) -> str:
    fallback = f"the endpoint returned HTTP {reply.status_code}"
    try:
        payload = json.loads(await reply.aread())
    except (httpx.HTTPError, json.JSONDecodeError, UnicodeDecodeError):
        return fallback
    error = payload.get("error") if isinstance(payload, dict) else None
    return error_message(error) if isinstance(error, dict) else fallback
