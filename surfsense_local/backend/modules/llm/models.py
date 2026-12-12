from dataclasses import replace
from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from modules.llm.model_type import ModelType
from modules.llm.profile import Fingerprint, Line, Tier, classify, from_name
from shared.db import Base, text_enum
from shared.secrets import decrypt, encrypt


class OnboardingCompletion(Base):
    __tablename__ = "onboarding_completion"
    __table_args__ = (CheckConstraint("id = 1", name="singleton"),)

    # Presence of this singleton row means model onboarding has finished.
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    completed_at: Mapped[datetime] = mapped_column(server_default=func.now())


class SelectedModel(Base):
    __tablename__ = "selected_models"
    __table_args__ = (
        CheckConstraint(
            # A connection is required exactly when the runtime is remote;
            # the local text runtime and the bundled sd-server and audio.cpp
            # all answer on this machine, so none carries a connection.
            "(provider IN ('llamacpp', 'sdcpp', 'audiocpp') AND connection_id IS NULL) OR "
            "(provider = 'openai_compatible' AND connection_id IS NOT NULL)",
            name="provider_connection",
        ),
        CheckConstraint(
            # Each local runtime serves its own types: llama.cpp answers text,
            # sd-server draws, edits and animates, audio.cpp speaks and hears.
            "(provider <> 'llamacpp' OR model_type = 'text_gen') AND "
            "(provider <> 'sdcpp' OR model_type IN ('image_gen', 'image_edit', 'video_gen')) AND "
            "(provider <> 'audiocpp' OR model_type IN ('audio_gen', 'speech_to_text'))",
            name="local_runtime_type",
        ),
    )

    # One row per type, so the type is the key: choosing again updates in place.
    model_type: Mapped[ModelType] = mapped_column(
        text_enum(ModelType), primary_key=True
    )
    provider: Mapped[str]
    connection_id: Mapped[int | None] = mapped_column(
        ForeignKey("provider_connections.id", ondelete="CASCADE"), nullable=True
    )
    name: Mapped[str]
    # Collected when the model was chosen, so generation needs no network to
    # know how to prompt it. Null on a row chosen before tiering shipped.
    params_b: Mapped[float | None]
    vendor: Mapped[str | None]
    line: Mapped[Line | None] = mapped_column(text_enum(Line))
    # What the user set for this model that no endpoint states, keyed by the
    # slice that owns each entry: `voices` belongs to `llm/voices`, while
    # provider-declared reasoning controls are kept by `llm/reasoning`. Null
    # until something is set, and cleared when the slot takes another model.
    settings: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )
    # Joined, so the tier can be read off the loop without a lazy load: the row
    # always arrives with its connection's host.
    connection: Mapped["ProviderConnection | None"] = relationship(lazy="joined")

    @property
    def fingerprint(self) -> Fingerprint:
        """What was collected when this model was chosen, else what its name says."""
        if self.params_b is None and self.vendor is None and self.line is None:
            fingerprint = from_name(self.provider, self.name)
        else:
            fingerprint = Fingerprint(
                provider=self.provider,
                name=self.name,
                params_b=self.params_b,
                vendor=self.vendor,
                line=self.line,
            )
        return replace(fingerprint, loopback=self._on_this_machine())

    def _on_this_machine(self) -> bool:
        # Imported here: the egress service imports this module for its rows.
        from modules.egress.service import host_destination

        return (
            self.connection is not None
            and host_destination(self.connection.base_url) is None
        )

    @property
    def tier(self) -> Tier:
        """Which of the three prompts this model gets."""
        return classify(self.fingerprint)


class ProviderConnection(Base):
    __tablename__ = "provider_connections"
    __table_args__ = (
        CheckConstraint("provider = 'openai_compatible'", name="provider"),
        CheckConstraint(
            "auth_kind IN ('api_key', 'chatgpt', 'claude_plan', 'elevenlabs')",
            name="auth_kind",
        ),
        UniqueConstraint("label"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(collation="NOCASE"))
    provider: Mapped[str]
    base_url: Mapped[str]
    # The manifest provider this reaches, so its models are read from that
    # provider's own entries; `custom` for anything the manifest does not list.
    catalog_provider: Mapped[str] = mapped_column(server_default="custom")
    api_key_ciphertext: Mapped[bytes | None]
    # `chatgpt` signs in with a ChatGPT account: no key, OAuth tokens instead.
    # `claude_plan` holds nothing: the user's own Claude Code keeps the sign-in.
    # `elevenlabs` holds a key like `api_key`, and speaks ElevenLabs' own API.
    auth_kind: Mapped[str] = mapped_column(server_default="api_key")
    # Encrypted JSON of the token set; NULL on a `chatgpt` row means signed out.
    oauth_ciphertext: Mapped[bytes | None]
    # Bumped by every refresh, so a process that lost the race uses the winner's.
    token_version: Mapped[int] = mapped_column(server_default="0")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    @property
    def api_key(self) -> str | None:
        if self.api_key_ciphertext is None:
            return None
        # A key this install's secret cannot open raises UnreadableSecretError,
        # which the API answers as 409 `unreadable_secret`: kept, so the user is
        # told to enter it again rather than finding it silently gone.
        return decrypt(self.api_key_ciphertext)

    @api_key.setter
    def api_key(self, value: str | None) -> None:
        self.api_key_ciphertext = None if value is None else encrypt(value)
