"""Every HTTP client the backend makes has decided about the system proxy.

One that has not sends a request for this machine to the proxy, which cannot reach it.
Nothing shows that where no proxy is set, so a new client is checked here instead.
"""

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

BACKEND = Path(__file__).resolve().parents[3]

OPENS_A_CLIENT = {"AsyncClient", "Client", "request", "stream"} | {
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "head",
}

# The installed app reaches the internet alone through these, as the proxy intends.
INTERNET_ONLY = {
    "modules/agent/plugin_tools/stop_plugin_calls.py",
    "modules/documents/web_sources/web_search/host_only_client.py",
    "modules/embedding/huggingface/hub.py",
    "modules/jobs/packs/delivery/pack_request.py",
    "modules/license/renewal/renewed_file.py",
    "modules/llm/catalog/local/engines/llamacpp/engine.py",
    "modules/llm/providers/elevenlabs/account.py",
    "modules/llm/providers/elevenlabs/speech.py",
    "modules/llm/providers/gradium/catalog.py",
    "modules/llm/providers/llamacpp/download.py",
    "modules/llm/subscriptions/chatgpt/id_token.py",
    "modules/llm/subscriptions/chatgpt/revocation.py",
    "modules/llm/subscriptions/chatgpt/token_endpoint.py",
    "modules/plugins/license_verdict/asked_verdict.py",
    "modules/plugins/lists/registry/registry_fetch.py",
    "modules/plugins/lists/registry/registry_icons.py",
    "modules/runtime_packs/office/download.py",
}


def _opens_a_client(node: ast.AST) -> bool:
    """`httpx.AsyncClient(…)`, `httpx.post(…)` and the like, from httpx2 too."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in OPENS_A_CLIENT
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in {"httpx", "httpx2"}
    )


def _decides(call: ast.Call) -> bool:
    """It ignores the proxy, or skips it for a request to this machine."""
    return any(
        keyword.arg == "trust_env"
        or (
            keyword.arg is None
            and isinstance(keyword.value, ast.Call)
            and isinstance(keyword.value.func, ast.Name)
            and keyword.value.func.id == "skip_proxy_for_loopback"
        )
        for keyword in call.keywords
    )


def test_every_client_decides_about_the_proxy() -> None:
    """Read from the source: no test run here has a proxy to fail behind."""
    undecided = {
        file.relative_to(BACKEND).as_posix()
        for package in ("api", "modules", "shared", "worker")
        for file in (BACKEND / package).rglob("*.py")
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if _opens_a_client(node) and not _decides(node)
    }

    assert undecided == INTERNET_ONLY, (
        "A client of the app's own processes takes `trust_env=False`; one of an "
        "address somebody chose takes `**skip_proxy_for_loopback(url)`. List it in "
        "INTERNET_ONLY only if it can never be pointed at this machine."
    )
