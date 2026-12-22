"""Requests to the app's own processes skip the system proxy.

httpx reads `HTTP_PROXY` and, on Windows and macOS, the system's proxy, with no
exception for loopback. A proxy on another host cannot reach 127.0.0.1, so a
running runtime read as down: "The local runtime is not running".
"""

import base64
import json
import socket
import threading
from collections.abc import Awaitable, Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from modules.agent.model_endpoint.model_address import ModelAddress
from modules.agent.model_endpoint.relay import relay
from modules.documents.models import Document, DocumentStatus, DocumentType
from modules.documents.web_sources.web_search.searxng import searxng_page
from modules.llm.connections.service import probe_connection
from modules.llm.providers.llamacpp import RouterClient
from modules.llm.providers.openai_compatible import (
    OpenAICompatibleChatProvider,
    OpenAICompatibleImageProvider,
)
from modules.plugins.remote.mcp_client.session import McpSession
from shared.loopback import is_loopback_url, skip_proxy_for_loopback
from tests.mcp_test_server import notes_server, serving
from worker.ingestion.audio.transcription_api import TranscriptionApi
from worker.notify import notify_document_updates

pytestmark = pytest.mark.unit

PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")

# Where the runtime sends `/moved.png`: a host on no network, so only a proxy
# can answer for it.
ELSEWHERE = "http://pictures.example.invalid/picture.png"

# One transparent pixel.
PICTURE = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)

# The API's answer to a worker that asks whether it can transcribe.
SPEECH_STATUS = json.dumps(
    {
        "ready": True,
        "reason": None,
        "model": "a-speech-model",
        "language_intent": "auto",
        "languages": [],
    }
).encode()


class _Runtime(BaseHTTPRequestHandler):
    """Answers `/v1/models` with no models, a search with no results, and a picture
    request with a link to its picture on the same server: `/picture.png`, or under
    `/moved/` `/moved.png`, which redirects to ELSEWHERE. Anything else is ok."""

    def do_GET(self) -> None:
        if self.path.endswith("/picture.png"):
            self._answer(PICTURE, "image/png")
        elif self.path.endswith("/moved.png"):
            self.send_response(302)
            self.send_header("location", ELSEWHERE)
            self.send_header("content-length", "0")
            self.end_headers()
        elif self.path.endswith("/models"):
            self._answer(b'{"data": []}')
        elif self.path.startswith("/search"):
            self._answer(b'{"results": []}')
        elif self.path == "/llm/transcription/status":
            self._answer(SPEECH_STATUS)
        else:
            self._answer(b'{"ok": 1}')

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("content-length", 0)))
        name = "moved.png" if self.path.startswith("/moved/") else "picture.png"
        link = f"http://127.0.0.1:{self.server.server_address[1]}/{name}"
        self._answer(json.dumps({"data": [{"url": link}]}).encode())

    def _answer(self, body: bytes, kind: str = "application/json") -> None:
        self.send_response(200)
        self.send_header("content-type", kind)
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


@pytest.fixture
def proxy(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Every proxy variable names a proxy that answers each request with the
    picture; yields the URLs it was asked for."""
    asked: list[str] = []

    class _Proxy(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            self.send_response(200)
            self.send_header("content-type", "image/png")
            self.send_header("content-length", str(len(PICTURE)))
            self.end_headers()
            self.wfile.write(PICTURE)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Proxy)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_address[1]}"
    for name in PROXY_VARIABLES:
        monkeypatch.setenv(name, address)
        monkeypatch.setenv(name.lower(), address)
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    try:
        yield asked
    finally:
        server.shutdown()
        server.server_close()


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


@pytest.mark.asyncio
@pytest.mark.usefixtures("dead_proxy")
async def test_a_picture_on_this_machine_is_drawn_past_a_proxy(runtime: str) -> None:
    """The app's own sd-server is an OpenAI-compatible connection to 127.0.0.1,
    and a picture it links to is fetched from there too."""
    provider = OpenAICompatibleImageProvider(0, f"{runtime}/v1")
    image = await provider.generate("sd", "a lighthouse")
    assert image.content == PICTURE


async def _agent_turn(server: str) -> bool:
    async def done() -> None:
        pass

    address = ModelAddress(f"{server}/v1/chat/completions", {}, "gemma", ("gemma",))
    return (await relay(address, {"messages": []}, done)).status_code == 200


async def _connection_added(server: str) -> bool:
    return await probe_connection(f"{server}/v1", None) == []


async def _web_search(server: str) -> bool:
    return await searxng_page(server, "lighthouses", 0) == []


@pytest.mark.asyncio
@pytest.mark.usefixtures("dead_proxy")
@pytest.mark.parametrize("reaches", [_agent_turn, _connection_added, _web_search])
async def test_a_server_the_user_named_here_is_reached_past_a_proxy(
    runtime: str, reaches: Callable[[str], Awaitable[bool]]
) -> None:
    """An agent turn on a local model, adding Ollama, and a SearXNG of the user's."""
    assert await reaches(runtime)


@pytest.mark.asyncio
@pytest.mark.usefixtures("dead_proxy")
async def test_a_plugin_on_this_machine_is_reached_past_a_proxy() -> None:
    """Its server speaks through httpx2, which reads the proxy the same way."""
    with serving(notes_server().streamable_http_app()) as base:
        tools = await McpSession(f"{base}/mcp").list_tools()
    assert [tool.name for tool in tools] == ["search", "count"]


@pytest.mark.usefixtures("dead_proxy")
def test_a_worker_reaches_the_api_past_a_proxy(
    runtime: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """To transcribe, and to say that a document changed."""
    assert TranscriptionApi(runtime).status().ready

    monkeypatch.setenv("SURFSENSE_LOCAL_HOST", "127.0.0.1")
    monkeypatch.setenv("SURFSENSE_LOCAL_PORT", runtime.rsplit(":", 1)[1])
    notify_document_updates(
        Document(
            id=1,
            workspace_id=1,
            title="n",
            document_type=DocumentType.NOTE,
            status=DocumentStatus.READY,
        )
    )
    assert "could not notify" not in caplog.text


@pytest.mark.asyncio
async def test_a_picture_a_local_server_moves_elsewhere_goes_through_the_proxy(
    runtime: str, proxy: list[str]
) -> None:
    """Each request is routed on its own: the redirect from this machine to
    another host still takes the proxy a company network may require."""
    provider = OpenAICompatibleImageProvider(0, f"{runtime}/moved/v1")
    image = await provider.generate("sd", "a lighthouse")
    assert image.content == PICTURE
    assert proxy == [ELSEWHERE]


def test_the_options_leave_the_environment_in_force() -> None:
    """Only routes for this machine are added, the URL's own loopback address
    among them: the client still reads SSL_CERT_FILE and SSL_CERT_DIR, and the
    proxy for every other host."""
    options = skip_proxy_for_loopback("http://127.0.0.2:8080/v1")
    assert set(options) == {"mounts"}
    assert {"all://127.0.0.1", "all://127.0.0.2", "all://[::1]"} <= set(
        options["mounts"]
    )
    assert set(options["mounts"].values()) == {None}
    assert httpx.Client(**options).trust_env is True
    remote = skip_proxy_for_loopback("https://api.example.com/v1")
    assert "all://api.example.com" not in remote["mounts"]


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
