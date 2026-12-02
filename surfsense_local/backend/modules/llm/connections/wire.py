"""Which wire format a connection's text model is called in.

Three are spoken: OpenAI's chat completions, which almost every server
copies; OpenAI's Responses; and Anthropic's Messages. Anthropic also answers
on a chat-completions endpoint of its own, but that one drops prompt caching,
hides thinking and ignores a strict schema, so a key for Anthropic's own API
is never sent there.
"""

from enum import StrEnum
from urllib.parse import urlsplit

from modules.llm.catalog.remote.manifest.loader import remote_lookup
from modules.llm.connections.call_route import connection_route
from modules.llm.connections.key_headers import ANTHROPIC_HOST
from modules.llm.models import ProviderConnection
from modules.llm.providers.anthropic_messages import ModelRules, rules_from

# The manifest provider whose entries describe Claude as Anthropic serves it.
_ANTHROPIC = "anthropic"
_API_KEY = "api_key"


class Wire(StrEnum):
    OPENAI_CHAT = "openai_chat"
    OPENAI_RESPONSES = "openai_responses"
    ANTHROPIC_MESSAGES = "anthropic_messages"


def connection_wire(connection: ProviderConnection, model: str) -> Wire:
    """The format `model` answers in on this connection.

    Decided by the host, not by the catalog provider a connection names: a
    connection added as custom still reaches Anthropic's API, and a gateway
    that resells Claude speaks its own format, not Anthropic's.
    """
    if (
        connection.auth_kind == _API_KEY
        and urlsplit(connection.base_url).hostname == ANTHROPIC_HOST
    ):
        return Wire.ANTHROPIC_MESSAGES
    if connection_route(connection, model) == "responses":
        return Wire.OPENAI_RESPONSES
    return Wire.OPENAI_CHAT


def messages_rules(model: str) -> ModelRules:
    """What the manifest says this Claude model accepts in a request."""
    return rules_from(remote_lookup().served_model(model, _ANTHROPIC))
