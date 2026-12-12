"""A connection's text model is called in the wire format its host speaks.

A key for Anthropic's own API answers on /v1/messages. Anthropic's
chat-completions endpoint is never used for it: that one drops prompt
caching, hides thinking and ignores a strict schema.
"""

import pytest

from modules.llm.connections.text_generator import connection_generator
from modules.llm.connections.wire import Wire, connection_wire, messages_rules
from modules.llm.models import ProviderConnection
from modules.llm.providers.anthropic_messages import AnthropicMessagesProvider
from modules.llm.providers.openai_compatible import OpenAICompatibleChatProvider

pytestmark = pytest.mark.unit


def _connection(
    base_url: str, catalog_provider: str = "custom", auth_kind: str = "api_key"
) -> ProviderConnection:
    connection = ProviderConnection(
        label=catalog_provider,
        provider="openai_compatible",
        base_url=base_url,
        catalog_provider=catalog_provider,
        auth_kind=auth_kind,
    )
    connection.api_key = "secret"
    return connection


@pytest.mark.parametrize(
    "base_url", ["https://api.anthropic.com/v1", "https://api.anthropic.com"]
)
def test_an_anthropic_key_answers_on_the_messages_api(base_url: str) -> None:
    """With or without the version in the stored address."""
    connection = _connection(base_url, "anthropic")

    assert connection_wire(connection, "claude-opus-5-5") is Wire.ANTHROPIC_MESSAGES
    generator = connection_generator(None, connection, "claude-opus-5-5")
    assert isinstance(generator, AnthropicMessagesProvider)


def test_the_host_decides_not_the_catalog_provider_a_connection_names() -> None:
    """A connection added as custom still reaches Anthropic's API."""
    connection = _connection("https://api.anthropic.com/v1", "custom")

    assert connection_wire(connection, "claude-opus-5-5") is Wire.ANTHROPIC_MESSAGES


def test_a_gateway_that_resells_claude_keeps_its_own_format() -> None:
    """OpenRouter serves `anthropic/...` models in the OpenAI shape."""
    connection = _connection("https://openrouter.ai/api/v1", "openrouter")

    assert connection_wire(connection, "anthropic/claude-opus-5-5") is Wire.OPENAI_CHAT
    generator = connection_generator(None, connection, "anthropic/claude-opus-5-5")
    assert isinstance(generator, OpenAICompatibleChatProvider)


def test_a_chatgpt_plan_answers_on_responses() -> None:
    """Unchanged: a plan has only that route."""
    connection = _connection(
        "https://chatgpt.com/backend-api/codex", "openai", "chatgpt"
    )

    assert connection_wire(connection, "gpt-5") is Wire.OPENAI_RESPONSES


def test_each_claude_model_is_asked_by_what_the_manifest_says_it_takes() -> None:
    """Haiku 4.5 takes a thinking budget and a temperature; Opus 5.5 neither."""
    assert messages_rules("claude-haiku-4-5").thinking == "budget"
    assert messages_rules("claude-haiku-4-5").sampling is True
    assert messages_rules("claude-opus-5-5").thinking == "adaptive"
    assert messages_rules("claude-opus-5-5").sampling is False


def test_a_claude_model_the_manifest_lacks_is_asked_as_the_newest_are() -> None:
    """Newer than the manifest, so adaptive thinking and no temperature."""
    rules = messages_rules("claude-fable-9")

    assert (rules.thinking, rules.sampling, rules.output_limit) == (
        "adaptive",
        False,
        None,
    )
