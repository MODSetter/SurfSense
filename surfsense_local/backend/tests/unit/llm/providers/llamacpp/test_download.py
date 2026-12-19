"""Fetching a GGUF into the models directory.

SurfSense does this itself rather than asking the runtime to. llama-server is a
second process we do not proxy, so an in-process fetch is the only place
`egress.require()` can hold, and it also buys resume, checksums and the header
as the file lands.
"""

import hashlib
import threading

import httpx
import pytest

from modules.llm.providers.llamacpp import download, download_gguf
from modules.llm.providers.llamacpp.download import ChecksumMismatchError

pytestmark = pytest.mark.unit

BODY = b"GGUF" + b"x" * 4092
DIGEST = hashlib.sha256(BODY).hexdigest()


def serving(
    body: bytes,
    *,
    accept_ranges: bool = True,
    record: list | None = None,
    range_size: int | None = None,
):
    """A Hugging Face style file endpoint that honours Range when asked."""

    def handler(request: httpx.Request) -> httpx.Response:
        if record is not None:
            record.append(request.headers.get("Range"))
        span = request.headers.get("Range")
        headers = {"content-type": "application/octet-stream"}
        if accept_ranges:
            headers["accept-ranges"] = "bytes"
        if span and accept_ranges:
            start = int(span.removeprefix("bytes=").split("-")[0])
            if start >= len(body):
                # Hugging Face's CDN refuses a range that starts past the last byte.
                return httpx.Response(416, headers=headers)
            end = min(start + range_size, len(body)) if range_size else len(body)
            headers["Content-Range"] = f"bytes {start}-{end - 1}/{len(body)}"
            return httpx.Response(206, content=body[start:end], headers=headers)
        return httpx.Response(200, content=body, headers=headers)

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_a_download_lands_under_its_real_filename(tmp_path) -> None:
    """Real names, not llama.cpp's content addressed cache layout, because the
    router discovers the directory and reports what it finds."""
    steps = [
        s
        async for s in download_gguf(
            "https://hf.invalid/repo/resolve/main/m.gguf",
            tmp_path / "m.gguf",
            transport=serving(BODY),
        )
    ]

    assert (tmp_path / "m.gguf").read_bytes() == BODY
    assert steps[-1].completed == len(BODY)


@pytest.mark.asyncio
async def test_progress_is_reported_as_it_arrives(tmp_path) -> None:
    """The install route streams these straight through its NDJSON frames."""
    steps = [
        s
        async for s in download_gguf(
            "https://hf.invalid/repo/resolve/main/m.gguf",
            tmp_path / "m.gguf",
            transport=serving(BODY),
        )
    ]

    assert steps
    assert all(s.total == len(BODY) for s in steps)
    assert steps[-1].completed >= steps[0].completed


@pytest.mark.asyncio
async def test_an_interrupted_download_resumes_instead_of_restarting(tmp_path) -> None:
    """A model is gigabytes. Starting over because a laptop slept is not an option."""
    partial = tmp_path / "m.gguf.part"
    partial.write_bytes(BODY[:2000])
    ranges: list = []

    async for _ in download_gguf(
        "https://hf.invalid/repo/resolve/main/m.gguf",
        tmp_path / "m.gguf",
        transport=serving(BODY, record=ranges),
    ):
        pass

    assert ranges == ["bytes=2000-"]
    assert (tmp_path / "m.gguf").read_bytes() == BODY


@pytest.mark.asyncio
@pytest.mark.parametrize("sha256", [DIGEST, None])
async def test_a_resume_can_take_several_ranges(tmp_path, sha256) -> None:
    """A server can cap each response before the last byte of the file."""
    (tmp_path / "m.gguf.part").write_bytes(BODY[:2000])
    ranges: list = []

    steps = [
        step
        async for step in download_gguf(
            "https://hf.invalid/repo/resolve/main/m.gguf",
            tmp_path / "m.gguf",
            sha256=sha256,
            transport=serving(BODY, record=ranges, range_size=1000),
        )
    ]

    assert ranges == ["bytes=2000-", "bytes=3000-", "bytes=4000-"]
    assert all(step.total == len(BODY) for step in steps)
    assert [step.completed for step in steps if step.status == "complete"] == [
        len(BODY)
    ]
    assert (tmp_path / "m.gguf").read_bytes() == BODY


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "headers",
    [{"Content-Range": "bytes 1000-4095/4096"}, {}],
    ids=["wrong-start", "missing-content-range"],
)
async def test_an_unverified_range_leaves_the_part_intact(tmp_path, headers) -> None:
    """Only a range that proves it continues the part can be appended."""
    partial = tmp_path / "m.gguf.part"
    partial.write_bytes(BODY[:2000])

    def wrong_range(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            206,
            headers=headers,
            content=BODY[1000:],
        )

    with pytest.raises(httpx.RemoteProtocolError):
        async for _ in download_gguf(
            "https://hf.invalid/repo/resolve/main/m.gguf",
            tmp_path / "m.gguf",
            transport=httpx.MockTransport(wrong_range),
        ):
            pass

    assert partial.read_bytes() == BODY[:2000]
    assert not (tmp_path / "m.gguf").exists()


@pytest.mark.asyncio
async def test_progress_total_is_the_whole_file_when_the_range_is_ignored(
    tmp_path,
) -> None:
    """A server that answers 200 resends everything, so the part adds nothing."""
    (tmp_path / "m.gguf.part").write_bytes(BODY[:2000])

    steps = [
        s
        async for s in download_gguf(
            "https://hf.invalid/repo/resolve/main/m.gguf",
            tmp_path / "m.gguf",
            transport=serving(BODY, accept_ranges=False),
        )
    ]

    assert all(s.total == len(BODY) for s in steps)
    assert steps[-1].completed == len(BODY)
    assert (tmp_path / "m.gguf").read_bytes() == BODY


@pytest.mark.asyncio
async def test_a_part_holding_the_whole_file_is_installed_on_the_next_attempt(
    tmp_path,
) -> None:
    """A run stopped after the last byte and before the rename, such as an app
    quit while the file is checked, leaves a whole part: its range is refused."""
    (tmp_path / "m.gguf.part").write_bytes(BODY)

    async for _ in download_gguf(
        "https://hf.invalid/repo/resolve/main/m.gguf",
        tmp_path / "m.gguf",
        sha256=DIGEST,
        transport=serving(BODY),
    ):
        pass

    assert (tmp_path / "m.gguf").read_bytes() == BODY
    assert not (tmp_path / "m.gguf.part").exists()


@pytest.mark.asyncio
async def test_a_corrupt_part_holding_the_whole_length_is_not_installed(
    tmp_path,
) -> None:
    """A refused range only shows the part is long enough, so its checksum decides."""
    (tmp_path / "m.gguf.part").write_bytes(b"\x00" * len(BODY))

    with pytest.raises(ChecksumMismatchError, match="checksum"):
        async for _ in download_gguf(
            "https://hf.invalid/repo/resolve/main/m.gguf",
            tmp_path / "m.gguf",
            sha256=DIGEST,
            transport=serving(BODY),
        ):
            pass

    assert not (tmp_path / "m.gguf").exists()
    assert not (tmp_path / "m.gguf.part").exists()


@pytest.mark.asyncio
async def test_a_refused_part_without_a_checksum_is_fetched_again(tmp_path) -> None:
    """Nothing can vouch for an unpinned part, so it is dropped rather than
    installed, and the next attempt downloads the file whole."""
    url = "https://hf.invalid/repo/resolve/main/m.gguf"
    (tmp_path / "m.gguf.part").write_bytes(BODY + b"extra")

    with pytest.raises(httpx.HTTPStatusError):
        async for _ in download_gguf(url, tmp_path / "m.gguf", transport=serving(BODY)):
            pass

    assert not (tmp_path / "m.gguf").exists()
    assert not (tmp_path / "m.gguf.part").exists()

    async for _ in download_gguf(url, tmp_path / "m.gguf", transport=serving(BODY)):
        pass

    assert (tmp_path / "m.gguf").read_bytes() == BODY


@pytest.mark.asyncio
async def test_a_file_that_does_not_match_its_checksum_is_not_installed(
    tmp_path,
) -> None:
    """A truncated or tampered file must never be left where the router will
    discover it and try to load it, and the error names the file's URL, so an
    install can tell the user a retry is worth it and the log can say where."""
    url = "https://hf.invalid/repo/resolve/main/m.gguf"
    with pytest.raises(ChecksumMismatchError, match="checksum") as mismatch:
        async for _ in download_gguf(
            url,
            tmp_path / "m.gguf",
            sha256="0" * 64,
            transport=serving(BODY),
        ):
            pass

    assert not (tmp_path / "m.gguf").exists()
    assert mismatch.value.url == url
    assert mismatch.value.expected == "0" * 64
    assert mismatch.value.actual == DIGEST


@pytest.mark.asyncio
async def test_a_matching_checksum_installs(tmp_path) -> None:
    """The happy path, so the guard above cannot pass by rejecting everything."""
    async for _ in download_gguf(
        "https://hf.invalid/repo/resolve/main/m.gguf",
        tmp_path / "m.gguf",
        sha256=DIGEST,
        transport=serving(BODY),
    ):
        pass

    assert (tmp_path / "m.gguf").exists()


@pytest.mark.asyncio
async def test_a_cancelled_download_leaves_nothing_selectable(tmp_path) -> None:
    """Cancelling mid stream keeps the partial file for a later resume, and never
    puts a half model where the router would list it as installed."""
    stream = download_gguf(
        "https://hf.invalid/repo/resolve/main/m.gguf",
        tmp_path / "m.gguf",
        transport=serving(BODY),
    )
    async for _ in stream:
        break
    await stream.aclose()

    assert not (tmp_path / "m.gguf").exists()


@pytest.mark.asyncio
async def test_the_checksum_is_computed_off_the_event_loop(
    tmp_path, monkeypatch
) -> None:
    """Hashing a multi-GB model would otherwise freeze the API while it runs."""
    seen = []
    real = download._digest

    def spy(path):
        seen.append(threading.current_thread())
        return real(path)

    monkeypatch.setattr(download, "_digest", spy)

    async for _ in download_gguf(
        "https://hf.invalid/repo/resolve/main/m.gguf",
        tmp_path / "m.gguf",
        sha256=DIGEST,
        transport=serving(BODY),
    ):
        pass

    assert seen
    assert all(t is not threading.main_thread() for t in seen)
