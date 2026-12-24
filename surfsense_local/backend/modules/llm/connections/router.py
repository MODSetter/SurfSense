from contextlib import aclosing

import httpx
from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.dependencies import SessionDep, transact
from modules.egress import service as egress
from modules.jobs.settings.deleted_connection import forget_connection
from modules.llm.capability import capability_of
from modules.llm.catalog.remote.manifest.loader import remote_lookup
from modules.llm.catalog.remote.reads_images import remote_reads_images
from modules.llm.catalog.remote.rows import CUSTOM
from modules.llm.connections.console_refusals import refusal_words
from modules.llm.connections.discovery_failure import discovery_failure
from modules.llm.connections.elevenlabs_key import require_usable_key
from modules.llm.connections.listing import connection_models
from modules.llm.connections.serves import connection_serves
from modules.llm.connections.service import (
    normalize_base_url,
    probe_connection,
)
from modules.llm.connections.speech_client import speech_client
from modules.llm.connections.text_generator import connection_generator
from modules.llm.model_type import ModelType
from modules.llm.models import ProviderConnection
from modules.llm.providers.elevenlabs.account import ELEVENLABS
from modules.llm.providers.gradium.connection import GRADIUM
from modules.llm.providers.openai_compatible import (
    NonRetryableImageError,
    OpenAICompatibleImageProvider,
)
from modules.llm.providers.openai_compatible.chat import StreamedError
from modules.llm.providers.openai_compatible.speech import NonRetryableSpeechError
from modules.llm.providers.openai_responses import (
    PlanLimitError,
    SignInRequiredError,
)
from modules.llm.providers.protocols import SpokenTurn
from modules.llm.providers.types import Message
from modules.llm.schemas import (
    ChatTestRead,
    ConnectionModelRead,
    ConnectionRead,
    ConnectionWrite,
    ModelTestWrite,
    VoiceRead,
)
from modules.llm.selectable import selectable_for
from modules.llm.subscriptions.chatgpt import revocation
from modules.llm.subscriptions.chatgpt.account import CHATGPT
from modules.llm.subscriptions.chatgpt.tokens import read_tokens
from modules.llm.subscriptions.claude.account import CLAUDE_PLAN
from modules.llm.subscriptions.claude.errors import ClaudeSignInRequiredError
from modules.llm.subscriptions.claude.hosts import SIGN_IN_HOST, require_claude_hosts

router = APIRouter(prefix="/connections")

DEFAULT_IMAGE_TEST_PROMPT = "A simple blue circle centered on a plain white background."
DEFAULT_SPEECH_TEST_TEXT = "Hello. This is how your podcasts will sound."
DEFAULT_CHAT_TEST_PROMPT = "Reply with one short sentence confirming you can answer."
# Enough that a thinking model reaches its answer, and still little enough that
# testing cannot run a bill up. A plain answer never approaches this, because the
# reply is cut at its character limit as soon as text arrives; only a model
# spending the budget on a reasoning trace gets near it. At 64 such a model
# returned nothing at all, and was reported as broken.
CHAT_TEST_MAX_TOKENS = 1024
CHAT_TEST_MAX_CHARS = 600


def connection_read(connection: ProviderConnection) -> ConnectionRead:
    tokens = read_tokens(connection) if connection.auth_kind == CHATGPT else None
    return ConnectionRead(
        id=connection.id,
        label=connection.label,
        provider=connection.provider,
        base_url=connection.base_url,
        catalog_provider=connection.catalog_provider,
        has_api_key=connection.api_key_ciphertext is not None,
        auth_kind=connection.auth_kind,
        signed_in=tokens is not None,
        account_email=tokens.email if tokens is not None else None,
        serves=list(connection_serves(connection)),
        created_at=connection.created_at,
        updated_at=connection.updated_at,
    )


def _require_serves(connection: ProviderConnection, model_type: ModelType) -> None:
    if model_type not in connection_serves(connection):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"this connection does not serve {model_type.value}",
        )


def _candidate(payload: ConnectionWrite) -> tuple[str, str, str | None]:
    label = payload.label.strip()
    if not label:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "label must not be empty"
        )
    if payload.provider != "openai_compatible":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"unknown connection provider: {payload.provider}",
        )
    if payload.catalog_provider != CUSTOM and not remote_lookup().has_provider(
        payload.catalog_provider
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"unknown catalog provider: {payload.catalog_provider}",
        )
    try:
        base_url = normalize_base_url(payload.base_url)
    except ValueError as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)
        ) from error
    api_key = payload.api_key
    if api_key is not None:
        api_key = api_key.strip()
        if not api_key:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "api key must be null or non-empty",
            )
    return label, base_url, api_key


def _stored(session: Session, connection_id: int) -> ProviderConnection:
    connection = session.get(ProviderConnection, connection_id)
    if connection is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "connection not found")
    return connection


def allowed_connection(session: Session, connection_id: int) -> ProviderConnection:
    """The stored connection, once egress to its host is allowed."""
    connection = _stored(session, connection_id)
    egress.require(session, egress.host_destination(connection.base_url))
    if connection.auth_kind == CLAUDE_PLAN:
        # Claude Code also refreshes its sign-in on a host of its own.
        require_claude_hosts(session)
    return connection


def _requested_model(payload: ModelTestWrite) -> str:
    model = payload.model.strip()
    if not model:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "model name must not be empty",
        )
    return model


def save_connection(session: Session, connection: ProviderConnection) -> ConnectionRead:
    session.add(connection)
    try:
        session.flush()
    except IntegrityError as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "a connection with this label already exists"
        ) from error
    return connection_read(connection)


async def _probe_or_reject(
    session: Session, base_url: str, api_key: str | None, allow_unverified: bool
) -> None:
    await transact(session, egress.require, egress.host_destination(base_url))
    try:
        await probe_connection(base_url, api_key)
    except (httpx.HTTPError, ValueError) as error:
        if allow_unverified:
            return
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "unverified_connection",
                "message": "The endpoint's model list could not be verified.",
            },
        ) from error


@router.get("", response_model=list[ConnectionRead])
def list_connections(session: SessionDep) -> list[ConnectionRead]:
    connections = session.scalars(
        select(ProviderConnection).order_by(ProviderConnection.label)
    ).all()
    return [connection_read(connection) for connection in connections]


@router.post("", response_model=ConnectionRead, status_code=status.HTTP_201_CREATED)
async def create_connection(
    payload: ConnectionWrite, session: SessionDep
) -> ConnectionRead:
    label, base_url, api_key = _candidate(payload)
    await _probe_or_reject(session, base_url, api_key, payload.allow_unverified)
    connection = ProviderConnection(
        label=label,
        provider=payload.provider,
        base_url=base_url,
        catalog_provider=payload.catalog_provider,
        api_key=api_key,
    )
    return await transact(session, save_connection, connection)


@router.put("/{connection_id}", response_model=ConnectionRead)
async def update_connection(
    connection_id: int, payload: ConnectionWrite, session: SessionDep
) -> ConnectionRead:
    connection = await transact(session, _stored, connection_id)
    if connection.auth_kind in (CHATGPT, CLAUDE_PLAN):
        return await transact(session, _rename, connection, payload)
    if connection.auth_kind == ELEVENLABS:
        # Its address is fixed; a new key replaces the old only once it works. Null
        # clears a key elsewhere, but this connection is nothing without one.
        if "api_key" in payload.model_fields_set:
            new_key = (payload.api_key or "").strip()
            if not new_key:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "an ElevenLabs connection needs a key; disconnect it to remove it",
                )
            await require_usable_key(session, connection.base_url, new_key)
            connection.api_key = new_key
        return await transact(session, _rename, connection, payload)
    if connection.auth_kind == GRADIUM:
        # Its address is fixed, and it is nothing without a key.
        if "api_key" in payload.model_fields_set:
            connection.api_key = gradium_key(payload.api_key)
        return await transact(session, _rename, connection, payload)
    label, base_url, submitted_key = _candidate(payload)
    api_key = (
        submitted_key if "api_key" in payload.model_fields_set else connection.api_key
    )
    await _probe_or_reject(session, base_url, api_key, payload.allow_unverified)
    connection.label = label
    connection.provider = payload.provider
    connection.base_url = base_url
    connection.catalog_provider = payload.catalog_provider
    connection.api_key = api_key
    return await transact(session, save_connection, connection)


def gradium_key(value: str | None) -> str:
    """A Gradium connection always needs a key, even when edited."""
    key = (value or "").strip()
    if not key:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "a Gradium connection needs a key; disconnect it to remove it",
        )
    # It travels as the `x-api-key` header, which carries ASCII alone.
    if not key.isascii():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "a Gradium key has only ASCII characters; paste it again from Gradium Studio",
        )
    return key


def _rename(
    session: Session, connection: ProviderConnection, payload: ConnectionWrite
) -> ConnectionRead:
    """A plan's address and sign-in are not the user's to edit; only its name is."""
    label = payload.label.strip()
    if not label:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "label must not be empty"
        )
    connection.label = label
    return save_connection(session, connection)


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_connection(connection_id: int, session: SessionDep) -> Response:
    connection = session.get(ProviderConnection, connection_id)
    if connection is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "connection not found")
    forgotten = (
        revocation.tokens_to_revoke(connection)
        if connection.auth_kind == CHATGPT
        else None
    )
    revoke = forgotten is not None and revocation.may_revoke(session)
    session.delete(connection)
    session.flush()
    forget_connection(session, connection_id)
    egress.forget_if_unused(session, egress.host_destination(connection.base_url))
    if connection.auth_kind == CLAUDE_PLAN:
        # No connection names the sign-in host, so nothing else would clear it.
        egress.forget_if_unused(session, f"host:{SIGN_IN_HOST}")
    # Committed first: the delete stands even if OpenAI never answers.
    session.commit()
    if revoke:
        revocation.revoke(forgotten)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{connection_id}/models", response_model=list[ConnectionModelRead])
async def list_connection_models(
    connection_id: int, session: SessionDep
) -> list[ConnectionModelRead]:
    connection = await transact(session, allowed_connection, connection_id)
    try:
        models = await connection_models(session, connection)
    except SignInRequiredError as error:
        raise _sign_in_required(error) from error
    except httpx.HTTPError as error:
        raise discovery_failure(error) from error
    except ValueError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    return [
        ConnectionModelRead(
            connection_id=connection.id,
            connection_label=connection.label,
            name=model.name,
            types=list(model.types),
            capability_source=model.capability_source,
            selectable_for=slots,
            unusable_reason=model.unusable_reason,
            reads_images=not model.unusable_reason
            and remote_reads_images(model.name, connection.catalog_provider),
            capability_level=capability_of(model.name, connection).level
            if ModelType.TEXT_GEN in slots
            else None,
            voices=[VoiceRead(id=v.id, label=v.label) for v in model.voices],
        )
        for model in models
        for slots in [
            []
            if model.unusable_reason
            else selectable_for(model.types, model.capability_known)
        ]
    ]


@router.post("/{connection_id}/chat-test")
async def test_connection_chat(
    connection_id: int, payload: ModelTestWrite, session: SessionDep
) -> ChatTestRead:
    """Answer once with this model, so a chat pick can be seen before it is made."""
    connection = await transact(session, allowed_connection, connection_id)
    model = _requested_model(payload)
    provider = connection_generator(session.get_bind(), connection, model)
    reply = ""
    try:
        # Closed explicitly: breaking on the cap leaves the stream open otherwise.
        async with aclosing(
            provider.chat(
                model,
                [Message("user", payload.prompt or DEFAULT_CHAT_TEST_PROMPT)],
                max_tokens=CHAT_TEST_MAX_TOKENS,
            )
        ) as stream:
            async for delta in stream:
                reply += delta
                if len(reply) >= CHAT_TEST_MAX_CHARS:
                    break
    except SignInRequiredError as error:
        raise _sign_in_required(error) from error
    except PlanLimitError as error:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "plan_limit", "message": str(error)},
        ) from error
    except StreamedError as error:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, f"chat request failed: {error}"
        ) from error
    except httpx.HTTPStatusError as error:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            refusal_words(error) or f"chat request failed: {error}",
        ) from error
    except httpx.HTTPError as error:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, f"chat request failed: {error}"
        ) from error
    except (ValueError, KeyError) as error:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "chat response could not be read"
        ) from error

    reply = reply.strip()
    if not reply:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "the model returned no text, which a reasoning model does when it "
            "spends the whole reply thinking",
        )
    return ChatTestRead(reply=reply[:CHAT_TEST_MAX_CHARS])


@router.post("/{connection_id}/image-test")
async def test_connection_image(
    connection_id: int, payload: ModelTestWrite, session: SessionDep
) -> Response:
    connection = await transact(session, allowed_connection, connection_id)
    _require_serves(connection, ModelType.IMAGE_GEN)

    provider = OpenAICompatibleImageProvider(
        connection.id, connection.base_url, connection.api_key
    )
    model = _requested_model(payload)
    try:
        image = await provider.generate(
            model, payload.prompt or DEFAULT_IMAGE_TEST_PROMPT
        )
    except NonRetryableImageError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    return Response(
        content=image.content,
        media_type=image.media_type,
        headers={"Cache-Control": "no-store"},
    )


@router.post("/{connection_id}/speech-test")
async def test_connection_speech(
    connection_id: int, payload: ModelTestWrite, session: SessionDep
) -> Response:
    """One line in the typed voice, or the server's default, so an audio model
    can be heard before it is chosen."""
    connection = await transact(session, allowed_connection, connection_id)
    _require_serves(connection, ModelType.AUDIO_GEN)
    model = _requested_model(payload)
    speech = speech_client(connection, model)
    # Empty leaves the voice to the server's default, where it has one.
    voice = (payload.voice or "").strip()
    line = SpokenTurn(voice, payload.prompt or DEFAULT_SPEECH_TEST_TEXT)
    try:
        # Only audio.cpp reads the language; a server infers it from the text.
        audio = await speech.synthesize([line], "")
    except NonRetryableSpeechError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    return Response(
        content=audio.content,
        media_type=audio.media_type,
        headers={"Cache-Control": "no-store"},
    )


def _sign_in_required(error: SignInRequiredError) -> HTTPException:
    """409 like `unreadable_secret`: the request is fine, the stored sign-in is not."""
    # A Claude plan's sign-in is Claude Code's, fixed in a terminal.
    code = (
        "claude_sign_in_required"
        if isinstance(error, ClaudeSignInRequiredError)
        else "sign_in_required"
    )
    return HTTPException(
        status.HTTP_409_CONFLICT,
        detail={"code": code, "message": str(error)},
    )
