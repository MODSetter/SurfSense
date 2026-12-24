"""Gradium's voices: the account's own and its catalog, in the order Gradium ranks
them, so a brief opens on its best two."""

from collections import Counter
from typing import Literal

import httpx

from modules.llm.voices.voice import Voice

__all__ = ["CatalogReadError", "catalog_voices"]

# The API answers 100 by default; the catalog held 1,876 in December 2026.
_PAGE_SIZE = 1000
# A bound on a catalog that keeps answering full pages.
_MAX_PAGES = 20
_TIMEOUT = 30.0
# Anything else, such as Neutral, is left ungrouped.
_GENDERS: dict[str, Literal["female", "male"]] = {"Female": "female", "Male": "male"}


class CatalogReadError(Exception):
    """The catalog could not be read; its message is what the user sees."""


def catalog_voices(
    base_url: str,
    api_key: str | None,
    *,
    transport: httpx.BaseTransport | None = None,
) -> list[Voice]:
    entries = _entries(base_url, api_key, transport)
    labels = _distinct_labels(entries)
    return [
        Voice(
            entry["uid"],
            labels[entry["uid"]],
            _GENDERS.get(entry.get("gender", "")),
            (entry["language"],) if entry.get("language") else (),
        )
        for entry in entries
    ]


def _entries(
    base_url: str, api_key: str | None, transport: httpx.BaseTransport | None
) -> list[dict]:
    entries: list[dict] = []
    with httpx.Client(
        base_url=base_url.rstrip("/"),
        headers={"x-api-key": api_key or ""},
        timeout=_TIMEOUT,
        transport=transport,
    ) as client:
        for page in range(_MAX_PAGES):
            params = {
                "include_catalog": "true",
                "limit": _PAGE_SIZE,
                "skip": page * _PAGE_SIZE,
            }
            try:
                reply = client.get("/voices/", params=params)
            except httpx.HTTPError as error:
                raise CatalogReadError(
                    f"Gradium could not be reached: {error}"
                ) from error
            if reply.is_error:
                raise CatalogReadError(_refusal(reply))
            try:
                batch = reply.json()
            except ValueError:
                batch = None
            if not isinstance(batch, list) or not all(map(_is_voice, batch)):
                raise CatalogReadError(
                    "Gradium answered with something other than voices"
                )
            entries += batch
            if len(batch) < _PAGE_SIZE:
                break
    return entries


def _is_voice(entry: object) -> bool:
    """An id, and text or nothing where a voice's name, gender and language go."""
    return (
        isinstance(entry, dict)
        and isinstance(entry.get("uid"), str)
        and bool(entry["uid"])
        and all(
            isinstance(entry.get(field), str | None)
            for field in ("name", "gender", "language")
        )
    )


def _refusal(reply: httpx.Response) -> str:
    try:
        detail = reply.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    return detail if isinstance(detail, str) and detail else f"HTTP {reply.status_code}"


def _distinct_labels(entries: list[dict]) -> dict[str, str]:
    """Each voice's label by id: names repeat, and a picker chooses by what it shows."""
    names = Counter(entry.get("name") or entry["uid"] for entry in entries)
    labels: dict[str, str] = {}
    for entry in entries:
        name = entry.get("name") or entry["uid"]
        labels[entry["uid"]] = (
            name if names[name] == 1 else f"{name} ({entry['uid'][:8]})"
        )
    return labels
