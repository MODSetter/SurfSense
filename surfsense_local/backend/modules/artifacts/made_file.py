"""A file a tool made itself, kept as a new artifact; Studio's job only reads and indexes it.

The tool has the bytes before the artifact exists, so the file is stored at
once and the artifact is usable straight away; the job adds the searchable
body (ADR-0003). It records what made it and what it came from, and keeps no
spec, so it is a document of its own and never a version of its inputs.
"""

import hashlib
import logging
from typing import Any

from pathvalidate import sanitize_filename
from sqlalchemy.orm import Session

from modules.artifacts.models import Artifact, ArtifactFile, ArtifactFileRole
from modules.artifacts.queued_job import queue_job
from modules.documents.models import Document, DocumentStatus, DocumentType
from modules.embedding.active import EmbeddingNotChosenError, require_active_index
from shared.config import get_storage_settings

logger = logging.getLogger(__name__)

MADE_KEY = "made_by"
TITLE_CHARS = 200
MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "html": "text/html",
    "summary": "text/markdown",
}
# A format whose file does not end in its key.
EXTENSION = {"summary": "md"}


class MadeFileRefusedError(Exception):
    """A file this service will not keep, in a sentence the caller passes on."""


def made_by(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    """What made an artifact's file, for one a tool made; None for any other."""
    made = (metadata or {}).get(MADE_KEY)
    return made if isinstance(made, dict) else None


def keep_made_file(
    session: Session,
    workspace_id: int,
    *,
    title: str,
    format: str,
    data: bytes,
    made_by: dict[str, Any],
    document_ids: list[int],
    artifact_ids: list[int],
    chat_thread_id: int | None,
) -> Artifact:
    """Store the file as a new pending artifact and queue the job that indexes it."""
    artifact = add_made_file(
        session,
        workspace_id,
        title=title,
        format=format,
        data=data,
        made_by=made_by,
        document_ids=document_ids,
        artifact_ids=artifact_ids,
        chat_thread_id=chat_thread_id,
    )
    queue_made_file(session, artifact)
    return artifact


def queue_made_file(session: Session, artifact: Artifact) -> None:
    """Commit, then queue the job: the worker is another process and must find the row."""
    queue_job(session, artifact)
    logger.info(
        "studio: kept made %s file as artifact %s", artifact.format, artifact.id
    )


def add_made_file(
    session: Session,
    workspace_id: int,
    *,
    title: str,
    format: str,
    data: bytes,
    made_by: dict[str, Any],
    document_ids: list[int],
    artifact_ids: list[int],
    chat_thread_id: int | None,
) -> Artifact:
    """The pending artifact and its stored file, flushed but not committed, for a caller adding more."""
    title = " ".join(title.split())
    if not 1 <= len(title) <= TITLE_CHARS:
        raise MadeFileRefusedError(f"Give a title of 1 to {TITLE_CHARS} characters.")
    # The job indexes the file; failing there would leave a file nobody can find.
    try:
        require_active_index(session)
    except EmbeddingNotChosenError as error:
        raise MadeFileRefusedError(
            "Studio is not ready on this computer: no embedding model is chosen yet."
        ) from error
    document = Document(
        workspace_id=workspace_id,
        title=title,
        document_type=DocumentType.ARTIFACT,
        status=DocumentStatus.PENDING,
    )
    session.add(document)
    session.flush()
    artifact = Artifact(
        document_id=document.id,
        workspace_id=workspace_id,
        format=format,
        chat_thread_id=chat_thread_id,
        artifact_metadata={
            MADE_KEY: made_by,
            "derived_from": {
                "document_ids": list(document_ids),
                "artifact_ids": list(artifact_ids),
            },
            "source_document_ids": list(document_ids),
            "prompt": None,
        },
    )
    session.add(artifact)
    session.flush()
    artifact.files.append(_stored(artifact, title, format, data))
    return artifact


def _stored(artifact: Artifact, title: str, format: str, data: bytes) -> ArtifactFile:
    """The bytes where Studio's job keeps a primary file, and their row."""
    storage = get_storage_settings()
    folder = storage.artifact_dir(artifact.workspace_id, artifact.id)
    folder.mkdir(parents=True, exist_ok=True)
    extension = EXTENSION.get(format, format)
    path = folder / f"{ArtifactFileRole.PRIMARY}.{extension}"
    path.write_bytes(data)
    stem = sanitize_filename(title, platform="universal") or "document"
    return ArtifactFile(
        role=ArtifactFileRole.PRIMARY,
        storage_key=str(path.relative_to(storage.data_dir)),
        original_filename=f"{stem}.{extension}",
        mime_type=MIME.get(format, "application/octet-stream"),
        size_bytes=len(data),
        checksum_sha256=hashlib.sha256(data).hexdigest(),
    )
