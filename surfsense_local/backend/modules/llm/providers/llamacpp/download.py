"""Fetch a GGUF into the models directory.

SurfSense downloads rather than delegating to `POST /models`, for one reason
that decides it and two that pay for it. llama-server is a second process we do
not proxy, so an in-process fetch is **the only place `egress.require()` can
hold**. It also buys resume, which matters because a model is gigabytes, and a
checksum, which matters because a half written file is indistinguishable from a
whole one to a runtime that discovers a directory.
"""

import asyncio
import hashlib
import re
from collections.abc import AsyncIterator
from pathlib import Path

import httpx

from modules.llm.providers.types import DownloadProgress

TIMEOUT = httpx.Timeout(600.0, connect=10.0)
_CHUNK = 1024 * 1024


class ChecksumMismatchError(ValueError):
    """A downloaded file's sha256 is not the one it was pinned to."""

    def __init__(self, url: str, name: str, expected: str, actual: str) -> None:
        self.url = url
        self.expected = expected
        self.actual = actual
        super().__init__(
            f"checksum mismatch for {name}: expected {expected}, got {actual}"
        )


def partial_path(destination: Path) -> Path:
    """Where `destination`'s bytes wait until the whole file is verified."""
    return destination.with_suffix(destination.suffix + ".part")


async def download_gguf(
    url: str,
    destination: Path,
    *,
    sha256: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> AsyncIterator[DownloadProgress]:
    """Stream a model to `destination`, yielding progress as it lands.

    Writes to a sibling `.part` file and renames only once the whole file is
    present and verified, so the router never discovers a partial model. A
    cancelled download keeps the `.part` for a later resume.
    """
    partial = partial_path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    done = partial.stat().st_size if partial.exists() else 0

    async with httpx.AsyncClient(
        timeout=TIMEOUT, transport=transport, follow_redirects=True
    ) as client:
        while True:
            headers = {"Range": f"bytes={done}-"} if done else {}
            async with client.stream("GET", url, headers=headers) as reply:
                # A run stopped between the last byte and the rename leaves the
                # whole file in the part. Its checksum can vouch for it.
                if done and reply.status_code == 416:
                    if sha256 is None:
                        partial.unlink(missing_ok=True)
                        reply.raise_for_status()
                    total = done
                    break

                reply.raise_for_status()
                if reply.status_code != 206:
                    # The server ignored our Range. Start the file over.
                    done = 0
                end, total = _response_span(reply, done)

                with partial.open("ab" if done else "wb") as handle:
                    async for chunk in reply.aiter_bytes(_CHUNK):
                        if end is not None and done + len(chunk) > end:
                            raise httpx.RemoteProtocolError(
                                "Download exceeds its range"
                            )
                        handle.write(chunk)
                        done += len(chunk)
                        yield DownloadProgress(
                            "downloading", completed=done, total=total
                        )

                # A server can cap a range before the end of the file.
                if end is None or done == total:
                    break
                if done != end:
                    raise httpx.RemoteProtocolError("Incomplete download range")

    if sha256 is not None:
        # Off the event loop: a model is gigabytes and hashing it takes seconds.
        actual = await asyncio.to_thread(_digest, partial)
        if actual != sha256:
            partial.unlink(missing_ok=True)
            raise ChecksumMismatchError(url, destination.name, sha256, actual)

    partial.replace(destination)
    yield DownloadProgress("complete", completed=done, total=total)


def _response_span(reply: httpx.Response, offset: int) -> tuple[int | None, int]:
    """The exclusive end of this range and the size of the whole file."""
    if reply.status_code != 206:
        return None, offset + int(reply.headers.get("content-length", 0))

    span = reply.headers.get("content-range")
    if not span:
        raise httpx.RemoteProtocolError("Missing Content-Range on a partial download")
    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", span, re.IGNORECASE)
    if match:
        start, last, total = map(int, match.groups())
        if start == offset and start <= last < total:
            return last + 1, total
    raise httpx.RemoteProtocolError(f"Unexpected range at byte {offset}: {span}")


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
