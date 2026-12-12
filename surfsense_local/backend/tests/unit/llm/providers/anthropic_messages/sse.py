"""Messages API streams as the API writes them, for the tests that read one."""

import json


def sse(*events: dict) -> str:
    """Each event as a named server-sent event, the way the API frames them."""
    return "".join(
        f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events
    )


def started(model: str = "claude-opus-5-5", **usage: int) -> dict:
    """`message_start`, with the prompt's usage."""
    return {
        "type": "message_start",
        "message": {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [],
            "stop_reason": None,
            "usage": {"input_tokens": 3, "output_tokens": 1, **usage},
        },
    }


def text(piece: str, index: int = 0) -> dict:
    """One piece of the answer."""
    return {
        "type": "content_block_delta",
        "index": index,
        "delta": {"type": "text_delta", "text": piece},
    }


def thinking(piece: str, index: int = 0) -> dict:
    """One piece of the thinking summary."""
    return {
        "type": "content_block_delta",
        "index": index,
        "delta": {"type": "thinking_delta", "thinking": piece},
    }


def ended(stop_reason: str = "end_turn", **delta: object) -> tuple[dict, dict]:
    """`message_delta` with the stop reason, then `message_stop`."""
    return (
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, **delta},
            "usage": {"output_tokens": 12},
        },
        {"type": "message_stop"},
    )


def answer(*pieces: str, **usage: int) -> str:
    """A whole reply that says `pieces` and ends normally."""
    return sse(started(**usage), *(text(p) for p in pieces), *ended())
