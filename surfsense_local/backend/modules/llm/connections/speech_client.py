from modules.llm.models import ProviderConnection
from modules.llm.providers.elevenlabs.account import ELEVENLABS
from modules.llm.providers.elevenlabs.speech import ElevenLabsSpeech
from modules.llm.providers.gradium.connection import GRADIUM
from modules.llm.providers.gradium.speech import GradiumSpeech
from modules.llm.providers.openai_compatible.speech import RemoteSpeech
from modules.llm.providers.protocols import TextToSpeech


def speech_client(connection: ProviderConnection, model: str) -> TextToSpeech:
    """What voices `model` on this connection: the one rule podcasts and tests share."""
    if connection.auth_kind == ELEVENLABS:
        client = ElevenLabsSpeech
    elif connection.auth_kind == GRADIUM:
        client = GradiumSpeech
    else:
        client = RemoteSpeech
    return client(model, base_url=connection.base_url, api_key=connection.api_key)
