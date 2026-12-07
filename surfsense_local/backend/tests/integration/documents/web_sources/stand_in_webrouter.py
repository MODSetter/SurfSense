"""WebRouter's vendors, stood in for by name, so no vendor is called."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from httpx import AsyncClient

from modules.documents.web_sources.web_search import webrouter_search


@dataclass
class Result:
    url: str
    title: str | None = None
    description: str | None = None


@dataclass
class Response:
    results: list[Result]


# What a vendor does when asked: its answer, an error to raise, or work to do first.
Answer = Response | Exception | Callable[[], Awaitable[Response | Exception]]


@dataclass
class Vendors:
    answers: dict[str, Answer]
    asked: list[str] = field(default_factory=list)

    def __call__(self, **_: Any) -> "Vendors":
        return self

    async def __aenter__(self) -> "Vendors":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def search(self, query: str, **options: Any) -> Response:
        self.asked.append(vendor(options["provider"]))
        answer = self.answers.get(vendor(options["provider"]), Response([]))
        if callable(answer):
            answer = await answer()
        if isinstance(answer, Exception):
            raise answer
        return answer


def vendors(monkeypatch: pytest.MonkeyPatch, answers: dict[str, Answer]) -> Vendors:
    """The vendors answering with `answers`; read `asked` for who was sent the query."""
    stand_in = Vendors(answers)
    monkeypatch.setattr(webrouter_search, "AsyncWebRouter", stand_in)
    return stand_in


async def turn_off(client: AsyncClient, host: str) -> None:
    """As switching a host off in Settings > Network does."""
    off = await client.put(
        "/egress", json={"destinations": [f"host:{host}"], "enabled": False}
    )
    assert off.status_code == 200, off.text


async def last_calls(client: AsyncClient) -> dict[str, Any]:
    """Each host's last call, as Settings > Network lists it."""
    rows = (await client.get("/egress")).json()
    return {r["destination"].removeprefix("host:"): r["last_call_at"] for r in rows}


def vendor(provider: Any) -> str:
    """A vendor's name, whether it is asked by name or as WebRouter's provider object."""
    return getattr(provider, "name", provider)
