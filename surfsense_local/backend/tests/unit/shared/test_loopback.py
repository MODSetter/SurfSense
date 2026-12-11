"""Requests to the app's own processes skip the system proxy.

httpx reads `HTTP_PROXY` and, on Windows and macOS, the system's proxy, with no
exception for loopback. A proxy on another host cannot reach 127.0.0.1, so a
running runtime read as down: "The local runtime is not running".
"""

import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from modules.llm.providers.llamacpp import RouterClient
from modules.llm.providers.openai_compatible import OpenAICompatibleChatProvider
from shared.loopback import is_loopback_url

pytestmark = pytest.mark.unit

PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")


class _Runtime(BaseHTTPRequestHandler):
    """Answers `/v1/models` with no models and anything else with ok."""

    def do_GET(self) -> None:
        body = b'{"data": []}' if self.path.endswith("/models") else b'{"ok": 1}'
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def runtime() -> Iterator[str]:
    """A runtime on this machine, at its URL."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Runtime)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def dead_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every proxy variable names a port nothing listens on."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    for name in PROXY_VARIABLES:
        monkeypatch.setenv(name, f"http://127.0.0.1:{port}")
        monkeypatch.setenv(name.lower(), f"http://127.0.0.1:{port}")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)


@pytest.mark.asyncio
@pytest.mark.usefixtures("dead_proxy")
async def test_a_client_that_trusts_the_proxy_cannot_reach_the_runtime(
    runtime: str,
) -> None:
    """The failure the rest of this file guards against."""
    async with httpx.AsyncClient() as client:
        with pytest.raises(httpx.HTTPError):
            await client.get(f"{runtime}/health")


@pytest.mark.asyncio
@pytest.mark.usefixtures("dead_proxy")
async def test_the_router_is_reached_past_a_proxy(runtime: str) -> None:
    """The check every local choice makes before it is accepted."""
    assert await RouterClient(runtime).health() is True


@pytest.mark.asyncio
@pytest.mark.usefixtures("dead_proxy")
async def test_a_connection_on_this_machine_is_reached_past_a_proxy(
    runtime: str,
) -> None:
    """llama.cpp's chat, or a server such as Ollama the user added."""
    assert await OpenAICompatibleChatProvider(f"{runtime}/v1").models() == []


def test_a_remote_connection_still_follows_the_proxy() -> None:
    """A proxy someone set up for the internet stays in use there."""
    provider = OpenAICompatibleChatProvider("https://api.example.com/v1")
    assert provider._client().trust_env is True


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8080/v1",
        "http://127.5.6.7",
        "http://localhost:11434",
        "http://LocalHost.:1/",
        "http://ollama.localhost/v1",
        "http://[::1]:5000",
    ],
)
def test_this_machine_is_loopback(url: str) -> None:
    """Any loopback address, and localhost with its subdomains."""
    assert is_loopback_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "https://api.openai.com/v1",
        "http://192.168.1.20:11434",
        "http://0.0.0.0:8000",
        "http://localhost.example.com",
        "",
    ],
)
def test_anywhere_else_is_not(url: str) -> None:
    """A LAN server or 0.0.0.0 can still sit behind a proxy rule."""
    assert is_loopback_url(url) is False
