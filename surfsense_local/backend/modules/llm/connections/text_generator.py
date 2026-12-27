from sqlalchemy import Engine

from modules.llm.connections.wire import Wire, connection_wire, messages_rules
from modules.llm.models import ProviderConnection
from modules.llm.providers.anthropic_messages import AnthropicMessagesProvider
from modules.llm.providers.openai_compatible import OpenAICompatibleChatProvider
from modules.llm.providers.openai_responses import ApiKey, ResponsesChatProvider
from modules.llm.providers.protocols import Generator
from modules.llm.subscriptions.chatgpt.account import CHATGPT
from modules.llm.subscriptions.chatgpt.plan_models import plan_generator
from modules.llm.subscriptions.claude.account import CLAUDE_PLAN
from modules.llm.subscriptions.claude.plan_generator import claude_generator


def connection_generator(
    engine: Engine,
    connection: ProviderConnection,
    model: str,
    *,
    reads_images: bool = False,
) -> Generator:
    """How a connection's text model answers: the credential is the connection's,
    the wire format is its host's, and on an OpenAI-shaped host the route is the
    model's own, as its provider's manifest entry records it."""
    if connection.auth_kind == CHATGPT:
        return plan_generator(engine, connection, reads_images=reads_images)
    if connection.auth_kind == CLAUDE_PLAN:
        return claude_generator(engine)
    wire = connection_wire(connection, model)
    if wire is Wire.ANTHROPIC_MESSAGES:
        return AnthropicMessagesProvider(
            connection.base_url,
            connection.api_key,
            reads_images=reads_images,
            rules=messages_rules,
        )
    if wire is Wire.OPENAI_RESPONSES:
        return ResponsesChatProvider(
            connection.base_url, ApiKey(connection.api_key), reads_images=reads_images
        )
    return OpenAICompatibleChatProvider(
        connection.base_url, connection.api_key, reads_images=reads_images
    )
