from datetime import datetime

from pydantic import BaseModel, Field

from modules.artifacts.models import Artifact, ArtifactFileRole
from modules.artifacts.sharing.public_view import public_content, public_files


class ShareCreate(BaseModel):
    """Optional lifetime for a link; omitted means it lives until revoked."""

    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class ArtifactShareRead(BaseModel):
    """What the Studio panel needs to show Share, Copy link and Stop sharing.

    No absolute origin: the desktop app knows its API origin, and a hosted
    deployment may sit behind any proxy. `path` is the share-scoped route.
    """

    shared: bool
    token: str | None = None
    path: str | None = None
    created_at: datetime | None = None
    expires_at: datetime | None = None


class PublicFileRead(BaseModel):
    """A file a public reader may fetch; no storage key or local filename."""

    role: ArtifactFileRole
    mime_type: str
    size_bytes: int


class PublicNotebookRead(BaseModel):
    """The artifact as a public reader sees it: no ids, sources, prompts or paths."""

    title: str
    format: str
    content: str | None
    files: list[PublicFileRead]
    shared_at: datetime

    @classmethod
    def of(cls, artifact: Artifact, shared_at: datetime) -> "PublicNotebookRead":
        return cls(
            title=artifact.document.title,
            format=artifact.format,
            content=public_content(artifact),
            files=[
                PublicFileRead(
                    role=file.role,
                    mime_type=file.mime_type,
                    size_bytes=file.size_bytes,
                )
                for file in public_files(artifact)
            ],
            shared_at=shared_at,
        )
