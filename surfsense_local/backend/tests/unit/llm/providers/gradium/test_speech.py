"""Voicing a dialogue against a stand-in for Gradium on a local WebSocket."""

import asyncio
import base64
import io
import json
import urllib.request
import wave

import pytest
from websockets.asyncio.server import ServerConnection, serve

from modules.llm.connections.speech_client import speech_client
from modules.llm.models import ProviderConnection
from modules.llm.providers.gradium import speech as speech_module
from modules.llm.providers.gradium.connection import API_URL, GRADIUM
from modules.llm.providers.gradium.speech import GradiumSpeech
from modules.llm.providers.openai_compatible.speech import (
    NonRetryableSpeechError,
    RemoteSpeech,
)
from modules.llm.providers.protocols import SpokenTurn
from shared import cancellation
from worker.jobs import JobCancelledError

pytestmark = pytest.mark.unit

RATE = 48000
CHUNK = b"\x01\x00" * 3840


class StandIn:
    """Answers each session as the protocol does, and keeps what it was sent."""

    def __init__(
        self,
        error: str | None = None,
        *,
        audio: object = base64.b64encode(CHUNK).decode(),
        stall: bool = False,
    ) -> None:
        self.sessions: list[list[dict]] = []
        self.headers: list[str | None] = []
        self.paths: list[str] = []
        self.hung_up = False
        self._error = error
        # What each line's `audio` message carries; None sends no audio at all.
        self._audio = audio
        # Never answers after `ready`, so only a hang-up ends the session.
        self._stall = stall

    async def handle(self, socket: ServerConnection) -> None:
        self.headers.append(socket.request.headers.get("x-api-key"))
        self.paths.append(socket.request.path)
        received: list[dict] = []
        self.sessions.append(received)
        received.append(json.loads(await socket.recv()))
        if self._error:
            await socket.send(json.dumps({"type": "error", "message": self._error}))
            return
        await socket.send(json.dumps({"type": "ready", "sample_rate": RATE}))
        async for raw in socket:
            message = json.loads(raw)
            received.append(message)
            if self._stall:
                continue
            if message["type"] == "text" and self._audio is not None:
                await socket.send(json.dumps({"type": "audio", "audio": self._audio}))
                await socket.send(json.dumps({"type": "text", "text": "w"}))
            if message["type"] == "end_of_stream":
                await socket.send(json.dumps({"type": "end_of_stream"}))
                return
        self.hung_up = True


async def voice(stand_in: StandIn, turns: list[SpokenTurn], api_key="secret"):
    """Voice `turns` against the stand-in, served at a base URL with a path."""
    async with serve(stand_in.handle, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = GradiumSpeech(
            "full-duplex-tts",
            base_url=f"http://127.0.0.1:{port}/api",
            api_key=api_key,
        )
        return await client.synthesize(turns, "en")


def frames(content: bytes) -> tuple[int, int]:
    """(rate, frame count) of a WAV."""
    with wave.open(io.BytesIO(content)) as audio:
        return audio.getframerate(), audio.getnframes()


async def test_speech_reaches_the_system_socks_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WebSockets prefer SOCKS when the system also offers an HTTPS proxy."""
    greetings = []

    async def proxy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        greetings.append(await reader.readexactly(3))
        # Refuse authentication so the session stops at the proxy.
        writer.write(b"\x05\xff")
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(proxy, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        proxies = {
            "socks": f"socks5h://127.0.0.1:{port}",
            "https": "http://127.0.0.1:1",
        }
        monkeypatch.setattr(urllib.request, "getproxies", lambda: proxies)
        monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: False)
        client = GradiumSpeech(
            "full-duplex-tts", base_url="https://speech.invalid", api_key=None
        )
        with pytest.raises(NonRetryableSpeechError):
            await client.synthesize([SpokenTurn("harper", "Hello.")], "en")

    assert greetings == [b"\x05\x01\x00"]


async def test_one_session_voices_each_distinct_voice_as_a_speaker() -> None:
    """Blank lines are left out; a voice keeps its speaker id when it speaks again."""
    stand_in = StandIn()

    audio = await voice(
        stand_in,
        [
            SpokenTurn("harper", "Hi there."),
            SpokenTurn("nolan", "Hello."),
            SpokenTurn("harper", "   "),
            SpokenTurn("harper", "Shall we start?"),
        ],
    )

    assert stand_in.paths == ["/api/speech/tts"]
    assert stand_in.headers == ["secret"]
    setup, *lines, end = stand_in.sessions[0]
    assert setup == {
        "type": "setup",
        "model_name": "full-duplex-tts",
        "output_format": "pcm",
        "voice_id": "harper",
        "additional_voice_ids": ["nolan"],
    }
    assert [(m["text"], m["speaker_id"]) for m in lines] == [
        ("Hi there.", 0),
        ("Hello.", 1),
        ("Shall we start?", 0),
    ]
    assert end == {"type": "end_of_stream"}
    assert audio.media_type == "audio/wav"
    assert frames(audio.content) == (RATE, 3 * 3840)


async def test_the_servers_error_is_what_the_user_reads() -> None:
    """A concurrency or duration refusal names itself."""
    with pytest.raises(NonRetryableSpeechError, match="Concurrency limit exceeded"):
        await voice(
            StandIn(error="Concurrency limit exceeded"), [SpokenTurn("a", "Hi.")]
        )


async def test_a_cancel_while_audio_is_awaited_hangs_up(monkeypatch) -> None:
    """One session voices the whole episode, so a cancel cannot wait for its end."""
    monkeypatch.setattr(speech_module, "_CANCEL_CHECK", 0.01)
    stand_in = StandIn(stall=True)

    def cancel_after_submission() -> None:
        if stand_in.sessions and stand_in.sessions[0][-1:] == [
            {"type": "end_of_stream"}
        ]:
            raise JobCancelledError

    with (
        cancellation.watching(cancel_after_submission),
        pytest.raises(JobCancelledError),
    ):
        await voice(stand_in, [SpokenTurn("a", "Hi.")])
    assert stand_in.hung_up


@pytest.mark.parametrize("audio", [None, "not base64!", 7])
async def test_missing_or_unreadable_audio_is_a_failure(audio: object) -> None:
    """An empty WAV must not pass for a voiced episode."""
    with pytest.raises(NonRetryableSpeechError, match="Gradium could not voice"):
        await voice(StandIn(audio=audio), [SpokenTurn("a", "Hi.")])


async def test_more_speakers_than_the_model_takes_is_refused_before_connecting() -> (
    None
):
    """Nothing is billed for a script the model cannot voice."""
    stand_in = StandIn()
    with pytest.raises(NonRetryableSpeechError, match="at most 3 speakers"):
        await voice(stand_in, [SpokenTurn(v, "Hi.") for v in "abcd"])
    assert stand_in.sessions == []


def test_only_a_gradium_connection_gets_this_client() -> None:
    """A key connection keeps /audio/speech, even at Gradium's address."""
    gradium = ProviderConnection(
        label="g", provider="openai_compatible", base_url=API_URL, auth_kind=GRADIUM
    )
    other = ProviderConnection(
        label="o", provider="openai_compatible", base_url=API_URL, auth_kind="api_key"
    )

    assert isinstance(speech_client(gradium, "full-duplex-tts"), GradiumSpeech)
    assert isinstance(speech_client(other, "full-duplex-tts"), RemoteSpeech)


async def test_a_blank_script_is_refused_before_connecting() -> None:
    """Whitespace alone cannot supply a speaker for setup."""
    stand_in = StandIn()
    with pytest.raises(NonRetryableSpeechError, match="no spoken text"):
        await voice(stand_in, [SpokenTurn("a", " \t ")])
    assert stand_in.sessions == []


async def test_cancelling_during_setup_sends_no_script() -> None:
    """A ready reply can arrive after the job was cancelled."""
    stand_in = StandIn(stall=True)

    def cancel_after_setup() -> None:
        if stand_in.sessions and stand_in.sessions[0]:
            raise JobCancelledError

    with cancellation.watching(cancel_after_setup), pytest.raises(JobCancelledError):
        await voice(stand_in, [SpokenTurn("a", "Hi."), SpokenTurn("b", "Hello.")])

    assert [message["type"] for message in stand_in.sessions[0]] == ["setup"]


async def test_pcm_samples_may_span_messages_but_must_be_complete() -> None:
    """A 16-bit sample can arrive one byte at a time."""
    turn = SpokenTurn("a", "Hi.")
    with pytest.raises(NonRetryableSpeechError, match="incomplete sample"):
        await voice(StandIn(audio="AQ=="), [turn])

    audio = await voice(StandIn(audio="AQ=="), [turn, turn])
    assert frames(audio.content) == (RATE, 1)
