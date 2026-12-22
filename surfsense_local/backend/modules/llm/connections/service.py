import asyncio
from dataclasses import dataclass, field, replace
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

import httpx

from modules.llm.catalog.remote.manifest.loader import remote_lookup
from modules.llm.catalog.remote.rows import CUSTOM
from modules.llm.connections.key_headers import key_headers
from modules.llm.connections.model_list_url import model_list_url
from modules.llm.connections.model_voices import voices_of
from modules.llm.connections.opencode_free_models import (
    listed_as_free,
    unusable_reason,
)
from modules.llm.model_type import ModelType
from modules.llm.models import ProviderConnection
from modules.llm.reasoning.discovery import reasoning_options_of
from modules.llm.voices.voice import Voice
from shared.loopback import skip_proxy_for_loopback

DISCOVERY_TIMEOUT = httpx.Timeout(10.0, connect=5.0)

# Where a model's capabilities came from. "declared" is the endpoint's own word
# for it, "catalog" the reviewed table shipped with the app. Nothing is guessed:
# an id neither source knows stays "unknown" and the picker says so.
CapabilitySource = Literal["declared", "catalog", "unknown"]


# What an endpoint's declared output modality says a model is for.
_DECLARED_AS = {
    "text": ModelType.TEXT_GEN,
    "image": ModelType.IMAGE_GEN,
    "video": ModelType.VIDEO_GEN,
    "audio": ModelType.AUDIO_GEN,
    # OpenRouter's word for text-to-speech output.
    "speech": ModelType.AUDIO_GEN,
}


@dataclass(frozen=True)
class DiscoveredModel:
    name: str
    types: tuple[ModelType, ...]
    capability_source: CapabilitySource
    # The manifest's own reason this model cannot be called through the
    # provider the connection names; None for a custom connection.
    unusable_reason: str | None = None
    # What the endpoint publishes for this model, as OpenRouter's `supported_voices`.
    voices: tuple[Voice, ...] = ()
    # Levels or switches the listing states for this model.
    reasoning_options: tuple[dict, ...] = ()

    @property
    def capability_known(self) -> bool:
        """Whether these capabilities are known rather than merely unlisted."""
        return self.capability_source != "unknown"


def normalize_base_url(value: str) -> str:
    raw = value.strip()
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as error:
        raise ValueError("base URL has an invalid port") from error
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("base URL must be an absolute HTTP(S) URL")
    if parsed.username or parsed.password:
        raise ValueError("base URL must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("base URL must not contain a query or fragment")

    host = parsed.hostname
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = f"{host}:{port}" if port is not None else host
    path = parsed.path.rstrip("/")
    return urlunsplit((parsed.scheme, netloc, path, "", ""))


def _modalities(entry: dict, key: str = "output_modalities") -> set[str]:
    raw = entry.get(key)
    if raw is None and isinstance(entry.get("architecture"), dict):
        raw = entry["architecture"].get(key)
    if not isinstance(raw, list):
        return set()
    return {
        value if isinstance(value, str) else value.get("type")
        for value in raw
        if isinstance(value, (str, dict))
    } - {None}


@dataclass
class _Entry:
    modalities: set[str] = field(default_factory=set)
    inputs: set[str] = field(default_factory=set)
    voices: tuple[str, ...] = ()
    reasoning_options: tuple[dict, ...] = ()
    free: bool | None = None


def _entries(payload: object) -> dict[str, _Entry]:
    """Enumerate a listing into id -> what the endpoint declares of it.

    Listing and classifying are kept apart because a full catalogue can take
    more than one request, and an id may appear in several of them. Collecting
    raw modalities first means classification runs once, over the union, with no
    ranking of partial answers to reconcile afterwards.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("model endpoint did not return an OpenAI list envelope")

    entries: dict[str, _Entry] = {}
    for entry in payload["data"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        name = entry["id"].strip()
        if not name:
            continue
        listed = entries.setdefault(name, _Entry())
        listed.modalities.update(_modalities(entry))
        listed.inputs.update(_modalities(entry, "input_modalities"))
        listed.voices = listed.voices or tuple(voices_of(entry))
        listed.reasoning_options = (
            listed.reasoning_options or reasoning_options_of(entry)
        )
        if listed.free is None:
            listed.free = listed_as_free(entry)
    return entries


def _classify(
    name: str,
    modalities: set[str],
    catalog_provider: str | None = None,
    inputs: frozenset[str] | set[str] = frozenset(),
    reasoning_options: tuple[dict, ...] = (),
) -> DiscoveredModel:
    """Resolve one model against every source, in order, first answer winning.

    The same three doors for every model from every endpoint: what the endpoint
    published, then the reviewed catalogue, then nothing. There is no fourth
    door that guesses. A connection that names its manifest provider reads that
    provider's entry first.
    """
    lookup = remote_lookup()
    # The same answer the remote catalog gives, from the one rule in lookup.py.
    unusable = lookup.unusable_reason(name, catalog_provider)
    if modalities:
        # `audio` and `speech` name one type; a model declaring both has it once.
        declared = tuple(
            dict.fromkeys(
                model_type
                for modality, model_type in _DECLARED_AS.items()
                if modality in modalities
            )
        )
        if ModelType.IMAGE_GEN in declared and "image" in inputs:
            # A picture in as well as out: it can edit, and keep a reference.
            declared = (*declared, ModelType.IMAGE_EDIT)
        return DiscoveredModel(
            name,
            declared,
            "declared",
            unusable,
            reasoning_options=reasoning_options,
        )
    catalogued = lookup.classify(name, provider=catalog_provider)
    if catalogued.known:
        # Enum order, so a model's types read the same wherever they are shown.
        types = tuple(t for t in ModelType if t in catalogued.types)
        return DiscoveredModel(
            name,
            types,
            "catalog",
            unusable,
            reasoning_options=reasoning_options,
        )
    return DiscoveredModel(
        name,
        (),
        "unknown",
        unusable,
        reasoning_options=reasoning_options,
    )


def parse_models(payload: object) -> list[DiscoveredModel]:
    return [
        _classify(
            name,
            listed.modalities,
            inputs=listed.inputs,
            reasoning_options=listed.reasoning_options,
        )
        for name, listed in _entries(payload).items()
    ]


async def _request_entries(
    base_url: str,
    api_key: str | None,
    *,
    every_modality: bool = False,
) -> dict[str, _Entry]:
    params = {"output_modalities": "all"} if every_modality else None
    async with httpx.AsyncClient(
        timeout=DISCOVERY_TIMEOUT,
        headers=key_headers(base_url, api_key),
        **skip_proxy_for_loopback(base_url),
    ) as client:
        reply = await client.get(model_list_url(base_url), params=params)
        reply.raise_for_status()
        return _entries(reply.json())


async def probe_connection(base_url: str, api_key: str | None) -> list[DiscoveredModel]:
    entries = await _request_entries(base_url, api_key)
    return [
        _classify(
            name,
            listed.modalities,
            inputs=listed.inputs,
            reasoning_options=listed.reasoning_options,
        )
        for name, listed in entries.items()
    ]


async def discover_models(connection: ProviderConnection) -> list[DiscoveredModel]:
    baseline, optional = await asyncio.gather(
        _request_entries(connection.base_url, connection.api_key),
        _optional_other_entries(connection.base_url, connection.api_key),
    )
    merged = baseline
    for name, other in optional.items():
        listed = merged.setdefault(name, _Entry())
        listed.modalities.update(other.modalities)
        listed.inputs.update(other.inputs)
        listed.voices = listed.voices or other.voices
        listed.reasoning_options = (
            listed.reasoning_options or other.reasoning_options
        )
        if listed.free is None:
            listed.free = other.free
    # `custom` names no manifest provider, so its models are read across all.
    provider = (
        None if connection.catalog_provider == CUSTOM else connection.catalog_provider
    )
    return sorted(
        (
            replace(
                classified := _classify(
                    name,
                    listed.modalities,
                    provider,
                    listed.inputs,
                    listed.reasoning_options,
                ),
                voices=tuple(Voice(v, v, None, ()) for v in listed.voices),
                unusable_reason=unusable_reason(
                    provider, listed.free, classified.unusable_reason
                ),
            )
            for name, listed in merged.items()
        ),
        key=lambda model: model.name.casefold(),
    )


async def _optional_other_entries(
    base_url: str, api_key: str | None
) -> dict[str, _Entry]:
    """Ask again for every modality, because a default listing may not hold them.

    OpenRouter's /models holds 464 models; `output_modalities=all` holds 635,
    among them its 46 image and 21 speech models. This is enumeration, not
    classification. An endpoint that ignores the parameter answers with the
    same set, so the union is a no-op and no provider has to be recognised.
    """
    try:
        return await _request_entries(base_url, api_key, every_modality=True)
    except (httpx.HTTPError, ValueError):
        return {}
