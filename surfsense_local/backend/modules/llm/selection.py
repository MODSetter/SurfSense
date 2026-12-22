import logging

import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import transact
from modules.documents.recordings.awaiting import mark_awaiting_pending, queue_requeued
from modules.embedding.choose import lock_chosen
from modules.events.broker import EventBroker
from modules.llm.capability.modes import carried_to_next_model
from modules.llm.catalog.local.dependencies import get_local_catalog
from modules.llm.connections.listing import connection_models
from modules.llm.connections.router import allowed_connection
from modules.llm.connections.serves import connection_serves
from modules.llm.connections.service import DiscoveredModel
from modules.llm.model_type import ModelType
from modules.llm.models import OnboardingCompletion, SelectedModel
from modules.llm.pictures_in.kept import keep_takes_pictures
from modules.llm.profile import Fingerprint, from_name
from modules.llm.providers import audiocpp, get_provider, llamacpp
from modules.llm.providers.openai_compatible import OpenAICompatibleChatProvider
from modules.llm.providers.openai_responses import SignInRequiredError
from modules.llm.providers.sdcpp import provider as sdcpp
from modules.llm.reasoning.options import remember_reasoning_options
from modules.llm.selectable import selectable_for

logger = logging.getLogger(__name__)


async def choose_model(
    session: Session,
    model_type: ModelType,
    provider_name: str,
    model_name: str,
    *,
    connection_id: int | None = None,
    allow_unlisted: bool = False,
    broker: EventBroker | None = None,
) -> SelectedModel:
    """`broker` tells open windows of recordings a speech model queues again."""
    model_name = model_name.strip()
    if not model_name:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "model name must not be empty",
        )

    listed: DiscoveredModel | None = None
    if provider_name == llamacpp.PROVIDER:
        await _validate_local(model_type, model_name, connection_id)
    elif provider_name == sdcpp.PROVIDER:
        _validate_local_image(model_type, model_name, connection_id)
    elif provider_name == audiocpp.PROVIDER:
        _validate_local_audio(model_type, model_name, connection_id)
    elif provider_name == "openai_compatible":
        listed = await _validate_remote(
            session, model_type, model_name, connection_id, allow_unlisted
        )
    else:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"unknown provider: {provider_name}",
        )

    fingerprint = await _collect(session, provider_name, model_name, connection_id)
    # An unlisted model is taken as words only: a picture it ignores is billed.
    takes_pictures = listed is not None and ModelType.IMAGE_EDIT in listed.types
    selected = await transact(
        session,
        _store,
        model_type,
        provider_name,
        connection_id,
        model_name,
        fingerprint,
        takes_pictures,
        listed.reasoning_options if listed is not None else (),
    )
    if model_type is ModelType.SPEECH_TO_TEXT:
        # Recordings uploaded before any speech model waited for this one.
        queue_requeued(await transact(session, mark_awaiting_pending), broker)
    logger.info(
        "llm: %s model %s/%s gets the %s prompt (params_b=%s vendor=%s line=%s)",
        model_type.value,
        provider_name,
        model_name,
        selected.tier,
        fingerprint.params_b,
        fingerprint.vendor,
        fingerprint.line,
    )
    return selected


async def _collect(
    session: Session,
    provider_name: str,
    model_name: str,
    connection_id: int | None,
) -> Fingerprint:
    """Ask the provider what it knows, once, so generation never has to."""
    try:
        if provider_name == llamacpp.PROVIDER:
            provider = get_provider(llamacpp.PROVIDER)
            return await provider.inspect(model_name)
        if provider_name == "openai_compatible":
            connection = await transact(session, allowed_connection, connection_id)
            remote = OpenAICompatibleChatProvider(
                connection.base_url, connection.api_key
            )
            return await remote.inspect(model_name)
    except (httpx.HTTPError, ValueError, AttributeError):
        pass
    # An endpoint that will not describe its models, or one that writes no prose
    # to prompt at all, leaves only the name.
    return from_name(provider_name, model_name)


def _store(
    session: Session,
    model_type: ModelType,
    provider_name: str,
    connection_id: int | None,
    model_name: str,
    fingerprint: Fingerprint,
    takes_pictures: bool = False,
    reasoning_options: tuple[dict, ...] = (),
) -> SelectedModel:
    selected = session.get(SelectedModel, model_type)
    if selected is None:
        selected = SelectedModel(model_type=model_type, name=model_name)
        session.add(selected)
    elif (selected.provider, selected.connection_id, selected.name) != (
        provider_name,
        connection_id,
        model_name,
    ):
        # Settings are the model's own; another model starts without them, but
        # each model's chat mode stays for when the slot comes back to it.
        selected.settings = carried_to_next_model(selected)
    selected.provider = provider_name
    selected.connection_id = connection_id
    selected.name = model_name
    selected.params_b = fingerprint.params_b
    selected.vendor = fingerprint.vendor
    selected.line = fingerprint.line
    if model_type is ModelType.IMAGE_GEN:
        keep_takes_pictures(selected, takes_pictures)
    if model_type is ModelType.TEXT_GEN:
        remember_reasoning_options(selected, reasoning_options)
    session.flush()
    # updated_at is set by the database; load it here rather than lazily on the loop.
    session.refresh(selected)
    return selected


def complete_onboarding(session: Session, embedding_model: str | None = None) -> bool:
    if session.get(SelectedModel, ModelType.TEXT_GEN) is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "chat model required",
        )
    lock_chosen(session, embedding_model)
    if session.get(OnboardingCompletion, 1) is None:
        session.add(OnboardingCompletion())
        session.flush()
    return True


def _validate_local_image(
    model_type: ModelType, model_name: str, connection_id: int | None
) -> None:
    """The bundled sd-server fills the slots the model's entry names, and only
    once downloaded."""
    if connection_id is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "local selections must not include a connection",
        )
    image = get_local_catalog().sdcpp.installed_image(model_name)
    if image is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"image model is not installed: {model_name}",
        )
    if model_type not in image.types:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{image.label} does not serve {model_type}",
        )


def _validate_local_audio(
    model_type: ModelType, model_name: str, connection_id: int | None
) -> None:
    """The bundled audio.cpp servers fill the audio_gen slot with an installed
    voice model and speech_to_text with an installed recogniser: Electron
    starts each on what its config names."""
    if model_type not in (ModelType.AUDIO_GEN, ModelType.SPEECH_TO_TEXT):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"the local audio runtime does not serve {model_type}",
        )
    if connection_id is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "local selections must not include a connection",
        )
    engine = get_local_catalog().audiocpp
    installed = (
        engine.installed_model(model_name)
        if model_type is ModelType.AUDIO_GEN
        else engine.installed_recogniser(model_name)
    )
    if installed is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"no installed audio model serves {model_type}: {model_name}",
        )


async def _validate_local(
    model_type: ModelType, model_name: str, connection_id: int | None
) -> None:
    if model_type is not ModelType.TEXT_GEN:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"the local text runtime does not serve {model_type}",
        )
    if connection_id is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "a local selection must not name a connection",
        )
    provider = get_provider(llamacpp.PROVIDER)
    if provider is None:  # pragma: no cover - fixed registry invariant
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "the local runtime is unavailable"
        )
    try:
        listed = await provider.models()
    except httpx.HTTPError as error:
        # Down, restarting, or not shipped with this build: the choice waits for it.
        # The cause goes to the log, where a report's copied log carries it.
        logger.warning("llm: the local runtime did not answer: %r", error)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {
                "code": "local_runtime_unavailable",
                "message": "The local runtime is not running, so a local model "
                "cannot be used yet.",
            },
        ) from error
    model = next((entry for entry in listed if entry.name == model_name), None)
    if model is None or not model.installed:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"model is not installed: {model_name}",
        )
    if model_type not in selectable_for(model.types, model.known):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"model does not support {model_type.value}: {model_name}",
        )


async def _validate_remote(
    session: Session,
    model_type: ModelType,
    model_name: str,
    connection_id: int | None,
    allow_unlisted: bool,
) -> DiscoveredModel | None:
    """The model as its connection lists it; None when chosen unlisted."""
    if connection_id is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "remote selections require a connection",
        )
    connection = await transact(session, allowed_connection, connection_id)
    # Before the unlisted override: no confirmation fills a slot it cannot serve.
    if model_type not in connection_serves(connection):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"this connection does not serve {model_type.value}",
        )
    try:
        models = await connection_models(session, connection)
    except (httpx.HTTPError, ValueError, SignInRequiredError) as error:
        if not allow_unlisted:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "connection models could not be verified; confirm manual selection",
            ) from error
        return None

    model = next((entry for entry in models if entry.name == model_name), None)
    if model is None:
        if allow_unlisted:
            return None
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"model is not listed by this connection: {model_name}",
        )
    # The same override as an unlisted model: a deliberate confirmation, never
    # the default, keeps a model the manifest cannot call reachable on purpose.
    if model.unusable_reason and not allow_unlisted:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"model cannot be used through this connection: {model_name}: "
            f"{model.unusable_reason}; confirm manual selection to choose it anyway",
        )
    if model_type not in selectable_for(model.types, model.capability_known):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"model does not support {model_type.value}: {model_name}",
        )
    return model
