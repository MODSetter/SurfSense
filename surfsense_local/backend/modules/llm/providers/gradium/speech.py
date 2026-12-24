"""Podcast voices from Gradium: one session for the episode, each distinct voice
one speaker, so a full-duplex model has the hosts react to one another."""

import asyncio
import base64
import binascii
import io
import json
import logging
import wave
from urllib.parse import urlsplit, urlunsplit

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import InvalidStatus, WebSocketException

from modules.llm.providers.gradium.connection import MAX_SPEAKERS
from modules.llm.providers.openai_compatible.speech import NonRetryableSpeechError
from modules.llm.providers.protocols import SpokenTurn, SynthesizedAudio
from shared import cancellation

__all__ = ["GradiumSpeech"]

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT = 10.0
# Between two messages; audio arrives in 80 ms chunks once it starts.
QUIET_TIMEOUT = 120.0
# One session voices the whole episode, so a cancel is looked for while it runs.
_CANCEL_CHECK = 1.0
# Raw 16-bit mono, wrapped here as WAV at the rate `ready` states.
_OUTPUT_FORMAT = "pcm"
_SAMPLE_BYTES = 2


class GradiumSpeech:
    def __init__(self, model: str, *, base_url: str, api_key: str | None) -> None:
        self._model = model
        self._url = _speech_url(base_url)
        self._api_key = api_key

    async def check_memory(self) -> None:
        """The server voices it, so nothing here has to fit."""

    async def synthesize(
        self, turns: list[SpokenTurn], language: str
    ) -> SynthesizedAudio:
        spoken = [turn for turn in turns if turn.text.strip()]
        if not spoken:
            raise NonRetryableSpeechError("The Gradium script has no spoken text")
        # Speaker ids follow first appearance.
        voices = list(dict.fromkeys(turn.voice for turn in spoken))
        if len(voices) > MAX_SPEAKERS:
            raise NonRetryableSpeechError(
                f"Gradium voices at most {MAX_SPEAKERS} speakers; "
                f"this script has {len(voices)}"
            )
        cancellation.raise_if_cancelled()
        logger.info("speech: gradium session, %s turns", len(spoken))
        return SynthesizedAudio(await self._session(spoken, voices), "audio/wav")

    async def _session(self, turns: list[SpokenTurn], voices: list[str]) -> bytes:
        try:
            async with connect(
                self._url,
                additional_headers={"x-api-key": self._api_key}
                if self._api_key
                else None,
                open_timeout=CONNECT_TIMEOUT,
                max_size=None,
            ) as socket:
                await socket.send(json.dumps(_setup(self._model, voices)))
                rate = await _ready_rate(socket)
                for turn in turns:
                    cancellation.raise_if_cancelled()
                    await socket.send(
                        json.dumps(
                            {
                                "type": "text",
                                "text": turn.text,
                                "speaker_id": voices.index(turn.voice),
                            }
                        )
                    )
                cancellation.raise_if_cancelled()
                await socket.send(json.dumps({"type": "end_of_stream"}))
                return _wav(await _audio(socket), rate)
        except InvalidStatus as error:
            raise _failure(f"HTTP {error.response.status_code}") from error
        except (WebSocketException, OSError, TimeoutError) as error:
            raise _failure(str(error) or type(error).__name__) from error


def _speech_url(base_url: str) -> str:
    parts = urlsplit(base_url.rstrip("/"))
    scheme = "wss" if parts.scheme == "https" else "ws"
    return urlunsplit((scheme, parts.netloc, f"{parts.path}/speech/tts", "", ""))


def _setup(model: str, voices: list[str]) -> dict:
    setup: dict = {
        "type": "setup",
        "model_name": model,
        "output_format": _OUTPUT_FORMAT,
    }
    # No voice leaves it to the server's default; only a test sends none.
    if voices[0]:
        setup["voice_id"] = voices[0]
    if len(voices) > 1:
        setup["additional_voice_ids"] = voices[1:]
    return setup


async def _ready_rate(socket: ClientConnection) -> int:
    message = await _next(socket)
    rate = message.get("sample_rate")
    if message.get("type") != "ready" or not isinstance(rate, int) or rate <= 0:
        raise _failure("it did not state a sample rate")
    return rate


async def _audio(socket: ClientConnection) -> bytes:
    pcm = bytearray()
    while True:
        message = await _next(socket)
        if message.get("type") == "audio":
            try:
                pcm += base64.b64decode(message["audio"], validate=True)
            except (KeyError, TypeError, binascii.Error) as error:
                raise _failure("it sent audio that could not be read") from error
        elif message.get("type") == "end_of_stream":
            if not pcm:
                raise _failure("it sent no audio")
            if len(pcm) % _SAMPLE_BYTES:
                raise _failure("it sent an incomplete sample")
            return bytes(pcm)


async def _next(socket: ClientConnection) -> dict:
    """The next message; an error ends the session with the server's words."""
    async with asyncio.timeout(QUIET_TIMEOUT):
        while True:
            cancellation.raise_if_cancelled()
            try:
                raw = await asyncio.wait_for(socket.recv(), _CANCEL_CHECK)
                break
            except TimeoutError:
                continue
    try:
        message = json.loads(raw)
    except ValueError as error:
        raise _failure("it answered with something other than JSON") from error
    if not isinstance(message, dict):
        raise _failure("it answered with something other than JSON")
    if message.get("type") == "error":
        raise _failure(str(message.get("message") or "no reason given"))
    return message


def _wav(pcm: bytes, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(_SAMPLE_BYTES)
        audio.setframerate(rate)
        audio.writeframes(pcm)
    return out.getvalue()


def _failure(words: str) -> NonRetryableSpeechError:
    return NonRetryableSpeechError(f"Gradium could not voice the dialogue: {words}")
