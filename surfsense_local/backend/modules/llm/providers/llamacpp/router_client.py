"""The HTTP surface llama-server exposes in router mode.

One sidecar process holds the models directory and spawns a worker per loaded
model. The router itself costs no device memory until something loads, and it
runs happily against an empty directory, so the lifecycle is testable before any
model exists.
"""

from dataclasses import dataclass

import httpx

# A load can take minutes on a large model; a health check is instant.
TIMEOUT = httpx.Timeout(600.0, connect=5.0)


@dataclass(frozen=True)
class RouterModel:
    """One model the router discovered, and whether it is resident."""

    id: str
    loaded: bool
    args: tuple[str, ...] = ()


class RouterClient:
    """Calls the router makes available. Chat is not here: it speaks OpenAI on
    `/v1/chat/completions`, so `OpenAICompatibleChatProvider` serves it unchanged
    rather than being reimplemented."""

    def __init__(
        self, base_url: str, *, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        # The app's own runtime: never through a proxy (shared/loopback.py).
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=TIMEOUT,
            transport=self._transport,
            trust_env=False,
        )

    async def health(self) -> bool:
        try:
            async with self._client() as client:
                return (await client.get("/health")).status_code == 200
        except httpx.HTTPError:
            return False

    async def is_router(self) -> bool:
        """Router mode, not single-model mode.

        Both answer /health, so this is the check that the sidecar came up the
        way we asked it to.
        """
        try:
            async with self._client() as client:
                reply = await client.get("/props")
                return reply.status_code == 200 and reply.json().get("role") == "router"
        except (httpx.HTTPError, ValueError):
            return False

    async def models(self) -> list[RouterModel]:
        async with self._client() as client:
            reply = await client.get("/models")
            reply.raise_for_status()
            rows = reply.json().get("data", [])
        return [
            RouterModel(
                id=row["id"],
                loaded=(row.get("status") or {}).get("value") == "loaded",
                args=tuple((row.get("status") or {}).get("args") or ()),
            )
            for row in rows
        ]

    async def raw_models(self) -> dict:
        """The `/models` payload as sent, for fields `RouterModel` does not carry."""
        async with self._client() as client:
            reply = await client.get("/models")
            reply.raise_for_status()
            return reply.json()

    async def props(self, model_id: str) -> dict:
        """One model's template capabilities and loaded settings."""
        try:
            async with self._client() as client:
                reply = await client.get("/props", params={"model": model_id})
                reply.raise_for_status()
                return reply.json()
        except (httpx.HTTPError, ValueError):
            # An older build, or a model that is not resident. Capabilities read
            # generously from an empty payload rather than failing the turn.
            return {}

    async def tokenize(self, model_id: str, text: str) -> int:
        """How many tokens this text costs, by the model's own tokenizer.

        Proxied to the loaded worker the same way `/props` is (`model` in the
        body), so it autoloads the model like any other request the router
        forwards. Raises rather than returning 0 on failure: a caller pricing a
        prompt from this must know the count did not come back, not mistake an
        error for an empty turn.
        """
        async with self._client() as client:
            reply = await client.post(
                "/tokenize",
                json={"model": model_id, "content": text, "add_special": False},
            )
            reply.raise_for_status()
            return len(reply.json().get("tokens", []))

    async def load(self, model_id: str) -> None:
        """Bring a model into memory, for a caller that means "load now".

        The chat path does not use this: the router loads on demand. This is for
        a deliberate warm up, such as after an install.

        Deliberately sends no arguments. The router accepts an `args` field and
        ignores it, measured; per-model flags come from the preset INI instead.

        A model that is already running is the state the caller wanted, so the
        400 llama.cpp answers in that case is not an error. Anything crossing
        this socket can be beaten to it by a request that loaded the model
        first, and that race is not worth reporting as a failure.
        """
        async with self._client() as client:
            reply = await client.post("/models/load", json={"model": model_id})
            if reply.status_code == 400 and _already_running(reply):
                return
            reply.raise_for_status()

    async def unload(self, model_id: str) -> None:
        async with self._client() as client:
            reply = await client.post("/models/unload", json={"model": model_id})
            reply.raise_for_status()

    async def delete(self, model_id: str) -> None:
        async with self._client() as client:
            reply = await client.request(
                "DELETE", "/models", params={"model": model_id}
            )
            reply.raise_for_status()


def _already_running(reply: httpx.Response) -> bool:
    """Whether a 400 is llama.cpp's `model is already running`.

    Read from the body it sent rather than from the status alone, because every
    other 400 on this route (`model is not found`, a missing name) really is a
    caller mistake.
    """
    try:
        payload = reply.json()
    except (httpx.HTTPError, ValueError):
        return False
    error = payload.get("error") if isinstance(payload, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    return isinstance(message, str) and "already running" in message
